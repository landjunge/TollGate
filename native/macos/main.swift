// Native display host. No budget, stop, provider or OS-permission grants.
import Cocoa
@preconcurrency import WebKit
import Darwin
import UniformTypeIdentifiers

@MainActor
final class TollGateHost: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler, NSWindowDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var backend: Process?
    var origin: DashboardOrigin?
    var documentGeneration = 0
    var terminating = false
    let familyGate = FamilySwitchGate()
    var magnet: FamilyWindowMagnet?
    let contentController = WKUserContentController()
    var english: Bool { Locale.preferredLanguages.first?.hasPrefix("de") != true }
    func text(_ de: String, _ en: String) -> String { english ? en : de }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let menu = NSMenu(), item = NSMenuItem(), appMenu = NSMenu()
        menu.addItem(item)
        appMenu.addItem(withTitle: text("TollGate beenden", "Quit TollGate"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.submenu = appMenu; NSApp.mainMenu = menu
        let configuration = WKWebViewConfiguration()
        configuration.userContentController = contentController
        contentController.add(self, name: "familySwitch")
        contentController.add(self, name: "magnet")
        contentController.addScriptMessageHandler(StoryChapter("tollgate") { [weak self] message in
            guard let self, message.webView === self.webView, let origin = self.origin else { return false }
            return origin.permitsMessage(mainFrame: message.frameInfo.isMainFrame,
                scheme: message.frameInfo.securityOrigin.protocol, host: message.frameInfo.securityOrigin.host,
                port: message.frameInfo.securityOrigin.port, frameURL: message.frameInfo.request.url,
                documentURL: self.webView.url)
        }, contentWorld: .page, name: "storyChapter")
        configuration.websiteDataStore = .nonPersistent()
        configuration.applicationNameForUserAgent = "TollGateDesktop"
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.uiDelegate = self; webView.navigationDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 800, height: 600),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.setFrame(NSRect(x: 0, y: 0, width: 1360, height: 780), display: false)
        window.title = "TollGate"; window.minSize = NSSize(width: 820, height: 620)
        window.contentView = webView; window.isReleasedWhenClosed = false; window.delegate = self
        window.center()
        // Magnet mode: shared family window frame (default on); this window's own frame is the join frame.
        let shared = FamilyWindowMagnet(window: window, initialFrame: window.frame,
                                        hasPeers: FamilyWindowMagnet.hasRunningPeers())
        shared.onStateChange = { [weak self] _ in self?.pushMagnetState() }
        magnet = shared
        window.makeKeyAndOrderFront(nil)
        Task { await startBackendAndLoad() }
        NSApp.activate(ignoringOtherApps: true)
    }

    func startBackendAndLoad() async {
        guard let runtime = NativeBackendRuntime(resources: Bundle.main.resourceURL) else {
            loadErrorPage(text("Konfiguriertes Python fehlt. Siehe native/macos/README.md.", "Configured Python is missing. See native/macos/README.md.")); return
        }
        guard await runtime.check() else {
            loadErrorPage(text("Python-Abhängigkeiten fehlen; kein automatischer Installationsversuch.", "Python dependencies are missing; no automatic installation attempted.")); return
        }
        guard !terminating else { return }
        do {
            let owned = try runtime.launch(), process = owned.process
            backend = process
            if await owned.confirm(whileWanted: { !self.terminating }) {
                origin = DashboardOrigin(port: owned.port)
                webView.load(URLRequest(url: URL(string: owned.origin + "/dashboard")!))
            } else if owned.dataInUse {
                loadErrorPage(text("Eine andere native TollGate-Instanz verwendet diesen Datenordner.",
                                   "Another native TollGate instance is using this data folder."))
            } else {
                if process.isRunning { process.terminate() }
                loadErrorPage(text("Eigenes Backend nicht bestätigt.", "Owned backend could not be confirmed."))
            }
        } catch {
            loadErrorPage(text("Backend konnte nicht gestartet werden.", "Backend could not be started."))
        }
    }
    func loadErrorPage(_ text: String) {
        origin = nil
        // All messages above are fixed native strings, never provider/user data.
        webView.loadHTMLString("<meta charset='utf-8'><p>\(text)</p>", baseURL: nil)
    }

    /// The page learns the Magnet state only from the host; it can only ask for a toggle.
    func pushMagnetState() {
        guard let enabled = magnet?.state?.enabled, backend?.isRunning == true, let origin, origin.permits(webView.url) else { return }
        webView.evaluateJavaScript("window.__tgMagnet && window.__tgMagnet(\(enabled));", completionHandler: nil)
    }
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        if view === webView { pushMagnetState() }
    }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard controller === contentController, message.webView === webView,
              message.name == "familySwitch" || message.name == "magnet",
              backend?.isRunning == true, let origin,
              origin.permitsMessage(mainFrame: message.frameInfo.isMainFrame,
                scheme: message.frameInfo.securityOrigin.protocol, host: message.frameInfo.securityOrigin.host,
                port: message.frameInfo.securityOrigin.port, frameURL: message.frameInfo.request.url, documentURL: webView.url)
        else { return }
        if message.name == "magnet" {
            if let body = message.body as? [String: Any], Set(body.keys) == ["action"], body["action"] as? String == "toggle" {
                magnet?.toggle()
            }
            return
        }
        guard let body = message.body as? [String: Any], Set(body.keys) == ["requestId", "appId"],
              let requestId = body["requestId"] as? String,
              requestId.range(of: "^[A-Za-z0-9_-]{1,128}$", options: .regularExpression) != nil,
              let appId = body["appId"] as? String, FamilySwitch.isValidTarget(appId) else { return }
        switch familyGate.begin(requestId) {
        case .duplicate: return // do not resolve/overwrite the original in-flight request
        case .busy: resolve(requestId, outcome: .failed); return
        case .unknown: resolve(requestId, outcome: .uncertain); return
        case .started: break
        }
        let generation = documentGeneration
        Task {
            let result = await NativeIPC.switchTarget(appId, sourcePid: ProcessInfo.processInfo.processIdentifier)
            familyGate.finish(result)
            // Never deliver a former document's receipt into its replacement.
            guard generation == documentGeneration, backend?.isRunning == true,
                  origin.permits(webView.url) else { return }
            resolve(requestId, outcome: result)
        }
    }
    func resolve(_ requestId: String, outcome: FamilySwitch.Outcome) {
        guard let id = FamilySwitch.jsonString(requestId), let result = FamilySwitch.jsonString(outcome.rawValue) else { return }
        webView.evaluateJavaScript("window.__tgFamilySwitchResolve && window.__tgFamilySwitchResolve(\(id), \(result));", completionHandler: nil)
    }
    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if view === webView, origin == nil, action.request.url?.absoluteString == "about:blank" {
            decisionHandler(.allow); return
        }
        // A click on a Showbox news source opens in the browser; this window stays on its own page.
        if view === webView, origin != nil, action.targetFrame == nil, action.navigationType == .linkActivated,
           let url = action.request.url, DashboardOrigin.isFamilySource(url) {
            NSWorkspace.shared.open(url); decisionHandler(.cancel); return
        }
        guard view === webView, backend?.isRunning == true, let origin, action.targetFrame != nil,
              origin.permits(action.request.url) else { decisionHandler(.cancel); return }
        decisionHandler(.allow)
    }
    func webView(_ view: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard view === webView, frame.isMainFrame, let origin, origin.permits(frame.request.url), let window
        else { completionHandler(nil); return }
        let dialog = NSOpenPanel()
        dialog.allowedContentTypes = [.mp3]
        dialog.beginSheetModal(for: window) { answer in completionHandler(answer == .OK ? dialog.urls : nil) }
    }
    func webView(_ view: WKWebView, decidePolicyFor response: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if view === webView, origin == nil, response.response.url?.absoluteString == "about:blank" {
            decisionHandler(.allow); return
        }
        guard view === webView, backend?.isRunning == true, let origin, origin.permits(response.response.url) else {
            decisionHandler(.cancel); return
        }
        decisionHandler(.allow)
    }
    func webView(_ view: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        if view === webView { documentGeneration += 1 }
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window?.makeKeyAndOrderFront(nil); return true
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool { sender.orderOut(nil); return false }
    func applicationWillTerminate(_ notification: Notification) {
        terminating = true; origin = nil
        if let backend, backend.isRunning { backend.terminate() }
    }
}

if CommandLine.arguments.dropFirst().first == NativeFamilyBackend.argument {
    guard CommandLine.arguments.count == 3 else { exit(2) }
    Task {
        exit(await NativeFamilyBackend.run(challenge: CommandLine.arguments[2],
                                           resources: Bundle.main.resourceURL))
    }
    dispatchMain()
}

MainActor.assumeIsolated {
    let host = TollGateHost()
    let app = NSApplication.shared
    app.delegate = host
    withExtendedLifetime(host) { app.run() }
}

// A panel can only read its own continuation and mark the next chapter.
// No URLs, file names, user content or app launches are accepted from JavaScript.
@MainActor
private final class StoryChapter: NSObject, WKScriptMessageHandlerWithReply {
    let product: String
    let owns: (WKScriptMessage) -> Bool
    init(_ product: String, owns: @escaping (WKScriptMessage) -> Bool) {
        self.product = product
        self.owns = owns
    }

    func userContentController(_ controller: WKUserContentController,
                               didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        let routes = ["kirabridge":"threaddesk", "threaddesk":"kiros", "kiros":"tollgate",
                      "tollgate":"4allpass", "4allpass":"agent-authority", "agent-authority":"blockdesign"]
        guard message.frameInfo.isMainFrame, owns(message),
              let target = routes[product], let op = message.body as? String else {
            replyHandler(false, nil)
            return
        }
        let base = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/KirasShowbox")
        do {
            if op == "complete" {
                try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
                try Data(UUID().uuidString.utf8).write(to: base.appendingPathComponent(target), options: .atomic)
                replyHandler(true, nil)
                return
            }
            if op == "read" {
                let file = try FileHandle(forReadingFrom: base.appendingPathComponent(product))
                defer { try? file.close() }
                let data = try file.read(upToCount: 37) ?? Data()
                if let token = String(data: data, encoding: .utf8), token.count <= 36,
                   !token.isEmpty, token.allSatisfy({ $0.isHexDigit || $0 == "-" }) {
                    replyHandler(token, nil)
                    return
                }
            }
        } catch { /* No pending chapter or local storage unavailable. */ }
        replyHandler(false, nil)
    }
}
