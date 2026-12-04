import Foundation

/// This store belongs to the owned desktop workspace. The WebView's network
/// origin and its nonpersistent credential store can continue to be ephemeral.
actor ShowboxStore {
    private let directory: URL
    private let capacity = 192 * 1024 * 1024

    init(environment: [String: String] = ProcessInfo.processInfo.environment) {
        let preference = environment["TOLLGATE_HOME"].flatMap { $0.isEmpty ? nil : $0 }
        let path = preference.map { ($0 as NSString).expandingTildeInPath }
        let data = path.map { URL(fileURLWithPath: $0, isDirectory: true) }
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".tollgate", isDirectory: true)
        directory = data.appendingPathComponent("User/Showbox", isDirectory: true)
    }

    enum Failure: Error { case invalid, capacity }

    private func identifier(_ value: Any?) -> String? {
        guard let value = value as? String,
              value.range(of: "^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$", options: .regularExpression) != nil
        else { return nil }
        return value
    }

    private func campaign(_ value: Any?, side: String) throws -> ([String: Any], [String: Any]) {
        guard let candidate = value as? [String: Any],
              let pointer = candidate["pointer"] as? [String: Any],
              pointer["app"] as? String == "tollgate", pointer["seite"] as? String == side,
              identifier(pointer["kampagne"]) != nil,
              let project = candidate["project"] as? [String: Any],
              project["app"] as? String == "tollgate", project["seite"] as? String == side,
              let files = candidate["files"] as? [String: String], files.count <= 3,
              files.values.allSatisfy({ $0.utf8.count <= 28 * 1024 * 1024 })
        else { throw Failure.invalid }
        return (candidate, pointer)
    }

    func run(_ raw: String) throws -> String {
        guard raw.utf8.count <= 57 * 1024 * 1024,
              let request = try JSONSerialization.jsonObject(with: Data(raw.utf8)) as? [String: Any],
              let side = request["side"] as? String, side == "links" || side == "rechts",
              let action = request["action"] as? String
        else { throw Failure.invalid }

        let path = directory.appendingPathComponent(side + ".json")
        var state: [String: Any] = [:]
        if FileManager.default.fileExists(atPath: path.path) {
            let values = try path.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey, .isSymbolicLinkKey])
            guard values.isRegularFile == true, values.isSymbolicLink != true,
                  let size = values.fileSize, size <= capacity else { throw Failure.invalid }
            state = try JSONSerialization.jsonObject(with: Data(contentsOf: path)) as? [String: Any] ?? [:]
        }
        if action == "read" {
            return String(decoding: try JSONSerialization.data(withJSONObject: state), as: UTF8.self)
        }

        var imported = state["imported"] as? [String: Any] ?? [:]
        let active = state["active"] as? [String: Any]
        let activePointer = active?["pointer"] as? [String: Any]
        switch action {
        case "accept":
            let (candidate, pointer) = try campaign(request["campaign"], side: side)
            let old = activePointer?["veroeffentlichung"] as? Int ?? 0
            guard let next = pointer["veroeffentlichung"] as? Int, next > 0 else { throw Failure.invalid }
            if old == next, pointer["sha256"] as? String != activePointer?["sha256"] as? String {
                throw Failure.invalid
            }
            if next > old {
                state["previous"] = active
                state["active"] = candidate
            }
        case "select":
            guard let selection = request["selection"] else { throw Failure.invalid }
            if selection is NSNull {
                state.removeValue(forKey: "selection")
            } else {
                guard let id = identifier(selection) else { throw Failure.invalid }
                state["selection"] = id
            }
        case "import":
            let (candidate, pointer) = try campaign(request["campaign"], side: side)
            guard let id = identifier(pointer["kampagne"]), id != activePointer?["kampagne"] as? String
            else { throw Failure.invalid }
            imported[id] = candidate
            state["imported"] = imported
            state["selection"] = id
        default:
            throw Failure.invalid
        }

        let bytes = try JSONSerialization.data(withJSONObject: state)
        guard bytes.count <= capacity else { throw Failure.capacity }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try bytes.write(to: path, options: .atomic)
        return String(decoding: bytes, as: UTF8.self)
    }
}
