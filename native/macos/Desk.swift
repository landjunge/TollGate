import SwiftUI

typealias Row = [String: Any]
extension Dictionary where Key == String, Value == Any {
    func str(_ key: String) -> String {
        guard let x = self[key], !(x is NSNull) else { return "—" }
        if let n = x as? NSNumber, CFGetTypeID(n) == CFBooleanGetTypeID() { return n.boolValue ? "✓" : "✕" }
        return String(describing: x)
    }
    func rows(_ key: String) -> [Row] { self[key] as? [Row] ?? [] }
    func obj(_ key: String) -> Row { self[key] as? Row ?? [:] }
    func yes(_ key: String) -> Bool { self[key] as? Bool == true }
    func money(_ key: String) -> String {
        guard let n = self[key] as? NSNumber else { return "—" }
        return "$" + NSDecimalNumber(decimal: n.decimalValue / 1000000).stringValue
    }
}

enum Panel: Int, CaseIterable {
    case history, usage, budget, compare, overview, agents, providers, proof, audit, dashboard
    func name(_ en: Bool) -> String {
        let labels = en ? ["Costs","Usage","Budgets","Compare","Overview","Agents","Providers","Resilience","Audit","Dashboard"]
            : ["Kosten","Verbrauch","Budgets","Vergleich","Übersicht","Agenten","Anbieter","Belastbarkeit","Audit","Dashboard"]
        return labels[rawValue]
    }
}

struct Selection: Equatable {
    let provider: String
    var model: String? = nil
    var account: String? = nil
}

struct Change: Identifiable {
    let id = UUID()
    let title: String
    let path: String
    let body: Row
    var consumer: String? = nil
    var creating = false
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@MainActor
final class Desk: ObservableObject {
    @Published var backend: NativeBackendProcess?
    @Published var settings = false
    @Published var failure = ""
    @Published var busy = false
    @Published var writing = false
    @Published var local = false
    @Published var data: Row = [:]
    @Published var errors: [String:String] = [:]
    @Published var change: Change?
    @Published var result: Row = [:]
    @Published var selection: Selection?
    @Published var filter = ""
    @Published var preferLeft = true
    @AppStorage("tg.left") var left = true
    @AppStorage("tg.right") var right = true
    @AppStorage("tg.showLeft") var showLeft = true
    @AppStorage("tg.showRight") var showRight = true
    @AppStorage("tg.languageEN") var en = Locale.preferredLanguages.first?.hasPrefix("de") != true
    @AppStorage("tg.panel") var panel = Panel.dashboard
    @AppStorage("tg.month") var month = false
    @Published var denied = false
    var key = ""
    private var generation = 0
    private let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = 15
        return URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
    }()

    func t(_ de: String, _ english: String) -> String { en ? english : de }
    var status: Row { data.obj("status") }
    var control: Row { data.obj("control") }
    var server: Bool? {
        if (status["consecutive_failures"] as? Int ?? 0) > 0 { return false }
        return status.yes("synced") && !status.yes("stale_warning") ? true : nil
    }
    var compact = false
    func toggle(left side: Bool) {
        if compact && left && right && preferLeft != side { preferLeft = side; return }
        if side { left.toggle(); preferLeft = left }
        else { right.toggle(); preferLeft = !right }
    }
    func reset() {
        left = true; right = true; preferLeft = true; selection = nil
        month = false; denied = false; panel = .history; filter = ""
        refresh()
    }
    func select(_ value: Selection?) {
        data.removeValue(forKey:"prices"); data.removeValue(forKey:"quota"); data.removeValue(forKey:"history")
        selection = value
        if value != nil { right = true; preferLeft = false }
        refresh()
    }

    static func route(_ path: String, _ query: [String:String]) -> String {
        var parts = URLComponents()
        parts.path = path
        parts.queryItems = query.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
        return parts.string!.replacingOccurrences(of: "+", with: "%2B")
    }
    static func segment(_ id: String) throws -> String {
        guard !id.isEmpty, id != ".", id != "..", !id.contains("/"),
              let value = id.addingPercentEncoding(withAllowedCharacters: .alphanumerics) else { throw URLError(.badURL) }
        return value
    }

    private func request(_ path: String, change: Change? = nil) async throws -> Any {
        guard let backend, backend.process.isRunning,
              let url = URL(string: backend.origin + "/v1/" + path) else { throw URLError(.cannotConnectToHost) }
        var req = URLRequest(url: url)
        let token = change?.consumer ?? key
        guard token.rangeOfCharacter(from: .controlCharacters) == nil else { throw URLError(.userAuthenticationRequired) }
        if !token.isEmpty {
            req.setValue(token, forHTTPHeaderField: "X-Consumer-Key")
            req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        }
        if let change {
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONSerialization.data(withJSONObject: change.body)
        }
        let (bytes, response) = try await session.data(for: req)
        guard backend.process.isRunning, let http = response as? HTTPURLResponse else { throw URLError(.networkConnectionLost) }
        guard (200..<300).contains(http.statusCode) else {
            let code = http.statusCode
            let hint = [401,403].contains(code) ? t(" · Schlüssel und Rechte prüfen", " · Check key and permissions") : ""
            throw NSError(domain: "TollGate", code: code, userInfo: [NSLocalizedDescriptionKey: "HTTP \(code)" + hint])
        }
        return try JSONSerialization.jsonObject(with: bytes)
    }

    func refresh() {
        generation += 1
        let revision = generation
        busy = true
        var routes = ["models":"provider-data/models","accounts":"accounting/accounts","status":"provider-data/status"]
        let selected = selection
        if let s = selected {
            if let id = try? Self.segment(s.provider) { routes["quota"] = "accounting/quota/" + id }
            if s.account == nil {
                var query = ["provider":s.provider]
                query["model"] = s.model
                routes["prices"] = Self.route("provider-data/prices", query)
            }
        }
        let allCredits = panel == .usage
        switch panel {
        case .history:
            var query = ["group":month ? "month" : "day"]
            query["provider"] = selected?.provider
            routes["history"] = Self.route("accounting/report/history",query)
        case .dashboard:
            routes["control"] = "control"
            routes["budget"] = "accounting/budget"
        case .budget: routes["budget"] = "accounting/budget"
        case .compare:
            routes["providers"] = "accounting/report/providers"
            routes["tasks"] = "accounting/report/per-task"
        case .audit: routes["audit"] = denied ? "audit?event=admit_deny&limit=40" : "audit?limit=40"
        case .overview, .proof:
            routes["control"] = "control"; routes["certificate"] = "certificate"
        case .agents, .providers: routes["control"] = "control"
        case .usage: break
        }
        Task {
            var next: Row = [:], problems: [String:String] = [:]
            for (name,path) in routes.sorted(by: { $0.key < $1.key }) {
                guard revision == generation else { return }
                do { next[name] = try await request(path) }
                catch { problems[name] = error.localizedDescription }
            }
            for account in next.rows("accounts") {
                let name = account.str("account_id")
                guard allCredits || selected?.account == name else { continue }
                guard revision == generation else { return }
                do { next["credit:"+name] = try await request("accounting/credit/" + Self.segment(name)) }
                catch { problems["credit:"+name] = error.localizedDescription }
            }
            guard revision == generation else { return }
            data = next; errors = problems; busy = false
            local = backend?.process.isRunning == true && !next.isEmpty
        }
    }

    static func validName(_ name: String) -> Bool {
        !name.hasPrefix("_") && name.range(of:"^[A-Za-z0-9._-]{1,64}\\z",options:.regularExpression) != nil
    }

    static func checkedPolicies(_ response: Row) throws -> Row {
        guard response.yes("ok"), let config = response["config"] as? Row,
              !config.yes("_corrupt"), let policies = config["consumer_envelopes"] as? Row,
              policies["_default"] is Row else { throw URLError(.cannotParseResponse) }
        return policies
    }

    static func patch(_ action: Change, config: Row) throws -> Change {
        let changes = action.body.obj("consumer_envelopes")
        guard config.yes("ok"), config["config"] is Row, changes.count == 1,
              let name = changes.keys.first, validName(name) else { throw URLError(.cannotParseResponse) }
        let policies = try checkedPolicies(config)
        guard policies[name] == nil || policies[name] is Row else { throw URLError(.cannotParseResponse) }
        guard !action.creating || policies[name] == nil else { throw CocoaError(.fileWriteFileExists) }
        var values = changes.obj(name)
        if policies[name] == nil {
            // A named policy replaces the entire inherited envelope in limits.py.
            var inherited = policies.obj("_default")
            for key in ["allowed_ops","allowed_intents"] {
                // limits.py also accepts delimited strings and mixed JSON lists.
                if let text = inherited[key] as? String {
                    let separators = CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn: ",;"))
                    if text.trimmingCharacters(in: separators).isEmpty { continue }
                } else if (inherited[key] as? [Any] ?? []).isEmpty { continue }
                values.removeValue(forKey:key)
            }
            inherited.merge(values) { _, edited in edited }
            values = inherited
        }
        return Change(title:name,path:"config",body:["consumer_envelopes":[name:values]])
    }

    private func prepare(_ action: Change) async throws -> Change {
        if action.path == "config" {
            return try Self.patch(action,config:try await request("config") as? Row ?? [:])
        }
        if action.path == "freeze" {
            _ = try Self.checkedPolicies(try await request("config") as? Row ?? [:])
        }
        if action.path == "invoke" {
            let auth = try await request("auth") as? Row ?? [:]
            guard let name = action.consumer, Self.validName(name) else { throw URLError(.badURL) }
            if auth.str("mode") == "open" { return action }
            guard auth.str("mode") == "auth", auth.str("viewer") == name else {
                throw URLError(.userAuthenticationRequired)
            }
            return Change(title:name,path:action.path,body:action.body)
        }
        return action
    }

    func submit(_ action: Change) {
        guard !writing else { return }
        writing = true
        Task {
            defer { writing = false; refresh() }
            do {
                let prepared = try await prepare(action)
                let reply = try await request(action.path, change: prepared) as? Row ?? [:]
                if action.path == "config" {
                    result = ["message": reply.yes("ok") ? t("Gespeichert","Saved") : t("Nicht bestätigt","Unconfirmed")]
                } else if action.path == "invoke" {
                    result = ["ok":reply.yes("ok"), "message":reply.obj("blocked")["message"] ?? reply["message"] ?? reply["error"] ?? "—"]
                } else { result = reply }
            } catch {
                result = ["message":t("Ergebnis unbestätigt · ","Result unconfirmed · ") + error.localizedDescription]
            }
        }
    }
}
