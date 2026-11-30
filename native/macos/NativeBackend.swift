import Foundation
import Darwin

// Reserve the listener until Process has inherited it as stdin (fd 0). There is
// no find-free-port/close/rebind interval and no adoption of another server.
final class ReservedLoopback {
    let handle: FileHandle
    let port: Int
    init() throws {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { throw NSError(domain: "TollGateListener", code: 1) }
        var address = sockaddr_in()
        address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        address.sin_family = sa_family_t(AF_INET)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        let bound = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { Darwin.bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
        var length = socklen_t(MemoryLayout<sockaddr_in>.size)
        let named = withUnsafeMutablePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(fd, $0, &length) }
        }
        guard bound == 0, named == 0, listen(fd, 128) == 0 else {
            close(fd); throw NSError(domain: "TollGateListener", code: 2)
        }
        port = Int(UInt16(bigEndian: address.sin_port))
        handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    }
}

struct NativeBackendRuntime {
    let executable: URL
    let bootstrap: String

    init?(resources: URL?) {
        guard let resources,
              let runtime = try? String(contentsOf: resources.appendingPathComponent("runtime-python.txt"), encoding: .utf8)
                .trimmingCharacters(in: .whitespacesAndNewlines),
              runtime.hasPrefix("/"), FileManager.default.isExecutableFile(atPath: runtime) else {
            return nil
        }
        executable = URL(fileURLWithPath: runtime)
        bootstrap = resources.appendingPathComponent("backend/backend_host.py").path
    }

    func check() async -> Bool {
        guard let result = await NativeIPC.run(executable: executable, arguments: ["-I", "-B", bootstrap, "--check"], timeout: 5) else {
            return false
        }
        return result.confirmed && result.status == 0
    }

    func launch(ownedByHelper: Bool = false) throws -> NativeBackendProcess {
        let listener = try ReservedLoopback(), process = Process(), nonce = UUID().uuidString
        process.executableURL = executable
        process.arguments = ["-I", "-B", bootstrap, "--serve-inherited"]
        var environment = ProcessInfo.processInfo.environment
        environment["TOLLGATE_NATIVE_NONCE"] = nonce
        environment["TOLLGATE_NATIVE_HELPER_PID"] = ownedByHelper ? String(getpid()) : nil
        process.environment = environment
        process.standardInput = listener.handle
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try process.run()
        try? listener.handle.close()
        return NativeBackendProcess(process: process, port: listener.port, nonce: nonce)
    }
}

struct NativeBackendProcess {
    let process: Process
    let port: Int
    let nonce: String

    var origin: String { "http://127.0.0.1:\(port)" }
    var dataInUse: Bool {
        !process.isRunning && process.terminationReason == .exit && process.terminationStatus == 75
    }

    func confirm(whileWanted: () -> Bool) async -> Bool {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 0.5
        configuration.timeoutIntervalForResource = 0.5
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        let deadline = ProcessInfo.processInfo.systemUptime + 12
        let readyURL = URL(string: origin + "/_native/ready")!
        while whileWanted() && process.isRunning && ProcessInfo.processInfo.systemUptime < deadline {
            if let (data, response) = try? await session.data(from: readyURL), data.count <= 4096,
               response.url == readyURL, (response as? HTTPURLResponse)?.statusCode == 200,
               let value = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
               value["nonce"] as? String == nonce, value["pid"] as? Int32 == process.processIdentifier,
               whileWanted(), process.isRunning {
                return true
            }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        return false
    }
}

enum NativeFamilyBackend {
    static let argument = "--family-backend"

    static func run(challenge: String, resources: URL?) async -> Int32 {
        guard challenge.utf8.count == 32,
              challenge.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }),
              isPipe(STDIN_FILENO), isPipe(STDOUT_FILENO), requesterPresent(),
              let runtime = NativeBackendRuntime(resources: resources), await runtime.check(),
              requesterPresent(),
              let backend = try? runtime.launch(ownedByHelper: true) else { return 1 }
        defer { if backend.process.isRunning { backend.process.terminate() } }
        _ = signal(SIGPIPE, SIG_IGN)
        var receipt: [String: Any] = [
            "schema": "tollgate.family-backend.v1", "challenge": challenge, "helper_pid": getpid()
        ]
        guard await backend.confirm(whileWanted: requesterPresent) else {
            if requesterPresent(), backend.dataInUse {
                receipt["status"] = "in_use"
                return emit(receipt) ? 75 : 1
            }
            return 1
        }
        receipt["status"] = "ready"
        receipt["origin"] = backend.origin
        receipt["backend_pid"] = backend.process.processIdentifier
        receipt["backend_nonce"] = backend.nonce
        guard requesterPresent(), backend.process.isRunning, emit(receipt) else { return 1 }

        while requesterPresent() && backend.process.isRunning {
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        guard backend.process.isRunning else { return 1 }
        backend.process.terminate()
        let shutdown = ProcessInfo.processInfo.systemUptime + 5
        while backend.process.isRunning && ProcessInfo.processInfo.systemUptime < shutdown {
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        return backend.process.isRunning ? 1 : 0
    }

    private static func isPipe(_ fd: Int32) -> Bool {
        var info = stat()
        return fstat(fd, &info) == 0 && (info.st_mode & S_IFMT) == S_IFIFO
    }

    private static func requesterPresent() -> Bool {
        var descriptor = pollfd(fd: STDIN_FILENO, events: Int16(POLLIN), revents: 0)
        // The input pipe is a lifetime handle. It carries no commands or data.
        return poll(&descriptor, 1, 0) == 0
    }

    private static func emit(_ receipt: [String: Any]) -> Bool {
        guard var data = try? JSONSerialization.data(withJSONObject: receipt), data.count < 1024 else {
            return false
        }
        data.append(10)
        do { try FileHandle.standardOutput.write(contentsOf: data); return true }
        catch { return false }
    }
}
