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

    init?(resources: URL?, home: URL = FileManager.default.homeDirectoryForCurrentUser) {
        guard let resources else { return nil }
        let files = FileManager.default
        let bundled = resources.appendingPathComponent("runtime", isDirectory: true)
        let runtime: URL
        if files.fileExists(atPath: bundled.path)
            || (try? files.destinationOfSymbolicLink(atPath: bundled.path)) != nil {
            runtime = bundled.appendingPathComponent("bin/python3.14")
            let bundlePath = resources.resolvingSymlinksInPath().appendingPathComponent("runtime").path
            guard runtime.resolvingSymlinksInPath().path.hasPrefix(bundlePath + "/") else { return nil }
        } else {
            guard let selected = try? String(contentsOf: resources.appendingPathComponent("runtime-python.txt"), encoding: .utf8)
                .trimmingCharacters(in: .whitespacesAndNewlines),
                selected.rangeOfCharacter(from: CharacterSet(charactersIn: "\r\n\0")) == nil
            else { return nil }
            if selected == "~/tollgate/.venv/bin/python" {
                runtime = home.appendingPathComponent("tollgate/.venv/bin/python")
            } else if selected.hasPrefix("/") {
                runtime = URL(fileURLWithPath: selected)
            } else {
                return nil
            }
        }
        var directory: ObjCBool = false
        guard files.fileExists(atPath: runtime.path, isDirectory: &directory), !directory.boolValue,
              files.isExecutableFile(atPath: runtime.path) else { return nil }
        executable = runtime
        bootstrap = resources.appendingPathComponent("backend/backend_host.py").path
    }

    enum Prerequisites { case ready, timedOut, failed }

    func prerequisites(timeout: TimeInterval) async -> Prerequisites {
        guard let result = await NativeIPC.run(executable: executable,
            arguments: ["-I", "-B", bootstrap, "--check"], timeout: timeout) else { return .failed }
        if result.timedOut { return .timedOut }
        return result.confirmed && result.status == 0 ? .ready : .failed
    }

    // The headless Family helper retains its own startup contract.
    func check() async -> Bool { await prerequisites(timeout: 5) == .ready }

    func launch() throws -> NativeBackendProcess {
        let listener = try ReservedLoopback(), process = Process(), nonce = UUID().uuidString
        process.executableURL = executable
        process.arguments = ["-I", "-B", bootstrap, "--serve-inherited"]
        var environment = ProcessInfo.processInfo.environment
        environment["TOLLGATE_NATIVE_NONCE"] = nonce
        environment["TOLLGATE_NATIVE_HELPER_PID"] = nil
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

    func confirm(timeout: TimeInterval, whileWanted: () -> Bool) async -> Bool {
        await Self.confirm(port: port, nonce: nonce, pid: process.processIdentifier, timeout: timeout) {
            whileWanted() && process.isRunning
        }
    }

    static func confirm(port: Int, nonce: String, pid: Int32, timeout: TimeInterval = 12, whileWanted: () -> Bool) async -> Bool {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 0.5
        configuration.timeoutIntervalForResource = 0.5
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        let deadline = ProcessInfo.processInfo.systemUptime + timeout
        let readyURL = URL(string: "http://127.0.0.1:\(port)/_native/ready")!
        while whileWanted() && ProcessInfo.processInfo.systemUptime < deadline {
            if let (data, response) = try? await session.data(from: readyURL), data.count <= 4096,
               response.url == readyURL, (response as? HTTPURLResponse)?.statusCode == 200,
               let value = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
               value["nonce"] as? String == nonce, value["pid"] as? Int32 == pid, whileWanted() {
                return true
            }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        return false
    }
}

// Only this helper spawns and reaps this child. Its PID cannot be reused
// between a successful WNOHANG check and a signal while it remains unreaped.
private final class FamilyBackendChild {
    let pid: pid_t
    let port: Int
    let nonce: String
    private var waitStatus: Int32?
    private var canWait = true

    init(runtime: NativeBackendRuntime) throws {
        let listener = try ReservedLoopback()
        let nonce = UUID().uuidString
        var environment = ProcessInfo.processInfo.environment
        environment["TOLLGATE_NATIVE_NONCE"] = nonce
        environment["TOLLGATE_NATIVE_HELPER_PID"] = String(getpid())

        var actions: posix_spawn_file_actions_t?
        try Self.checked(posix_spawn_file_actions_init(&actions))
        defer { posix_spawn_file_actions_destroy(&actions) }
        try Self.checked(posix_spawn_file_actions_adddup2(&actions, listener.handle.fileDescriptor, STDIN_FILENO))
        try Self.checked(posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, "/dev/null", O_WRONLY, 0))
        try Self.checked(posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, "/dev/null", O_WRONLY, 0))

        var attributes: posix_spawnattr_t?
        try Self.checked(posix_spawnattr_init(&attributes))
        defer { posix_spawnattr_destroy(&attributes) }
        // The helper can run on a dispatch thread with signals masked.
        var mask = sigset_t(), defaults = sigset_t()
        sigemptyset(&mask)
        sigemptyset(&defaults)
        sigaddset(&defaults, SIGTERM)
        try Self.checked(posix_spawnattr_setsigmask(&attributes, &mask))
        try Self.checked(posix_spawnattr_setsigdefault(&attributes, &defaults))
        let flags = POSIX_SPAWN_CLOEXEC_DEFAULT | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF
        try Self.checked(posix_spawnattr_setflags(&attributes, Int16(flags)))

        let command = runtime.executable.path
        let arguments = [command, "-I", "-B", runtime.bootstrap, "--serve-inherited"]
        var argv = arguments.map { strdup($0) } + [nil]
        var envp = environment.map { strdup("\($0.key)=\($0.value)") } + [nil]
        defer { argv.forEach { free($0) }; envp.forEach { free($0) } }
        guard !argv.dropLast().contains(nil), !envp.dropLast().contains(nil) else {
            throw POSIXError(.ENOMEM)
        }
        var child: pid_t = 0
        try Self.checked(posix_spawn(&child, command, &actions, &attributes, &argv, &envp))
        try? listener.handle.close()
        self.pid = child
        self.port = listener.port
        self.nonce = nonce
    }

    private static func checked(_ result: Int32) throws {
        if result != 0 { throw NSError(domain: NSPOSIXErrorDomain, code: Int(result)) }
    }

    var origin: String { "http://127.0.0.1:\(port)" }
    var dataInUse: Bool { !running() && waitStatus == 75 << 8 }

    func running() -> Bool {
        guard waitStatus == nil, canWait else { return false }
        var status: Int32 = 0
        var observed: pid_t
        repeat { observed = waitpid(pid, &status, WNOHANG) } while observed < 0 && errno == EINTR
        if observed == 0 { return true }
        if observed == pid { waitStatus = status }
        else { canWait = false }
        return false
    }

    func stop() async -> Bool {
        if running() { _ = kill(pid, SIGTERM) }
        await waitForExit(seconds: 3)
        if running() { _ = kill(pid, SIGKILL) }
        await waitForExit(seconds: 1)
        return waitStatus != nil
    }

    private func waitForExit(seconds: Double) async {
        let deadline = ProcessInfo.processInfo.systemUptime + seconds
        while running() && ProcessInfo.processInfo.systemUptime < deadline {
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
    }
}

enum NativeFamilyBackend {
    static let argument = "--family-backend"

    static func run(challenge: String, resources: URL?) async -> Int32 {
        guard challenge.utf8.count == 32,
              challenge.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }),
              isPipe(STDIN_FILENO), isPipe(STDOUT_FILENO), requesterPresent(),
              let runtime = NativeBackendRuntime(resources: resources), await runtime.check(),
              requesterPresent() else { return 1 }
        _ = signal(SIGCHLD, SIG_DFL)
        guard let backend = try? FamilyBackendChild(runtime: runtime) else { return 1 }
        _ = signal(SIGPIPE, SIG_IGN)
        let result = await session(backend, challenge: challenge)
        return await backend.stop() ? result : 1
    }

    private static func session(_ backend: FamilyBackendChild, challenge: String) async -> Int32 {
        var receipt: [String: Any] = [
            "schema": "tollgate.family-backend.v1", "challenge": challenge, "helper_pid": getpid()
        ]
        guard await NativeBackendProcess.confirm(port: backend.port, nonce: backend.nonce, pid: backend.pid,
                                                  whileWanted: { requesterPresent() && backend.running() }) else {
            if requesterPresent(), backend.dataInUse {
                receipt["status"] = "in_use"
                return emit(receipt) ? 75 : 1
            }
            return 1
        }
        receipt["status"] = "ready"
        receipt["origin"] = backend.origin
        receipt["backend_pid"] = backend.pid
        receipt["backend_nonce"] = backend.nonce
        guard requesterPresent(), backend.running(), emit(receipt) else { return 1 }

        while requesterPresent() && backend.running() {
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        return backend.running() ? 0 : 1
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
