// Native display host. No budget, stop, provider or OS-permission grants.
import Cocoa
@preconcurrency import WebKit
import Darwin
import UniformTypeIdentifiers

@MainActor
final class TollGateHost: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler, NSWindowDelegate, NSToolbarDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var backend: Process?
    var origin: DashboardOrigin?
    var documentGeneration = 0
    var terminating = false
    let familyGate = FamilySwitchGate()
    private weak var magnetButton: NSButton?
    private var workspaceItems: [NSToolbarItem] = []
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
        contentController.addUserScript(WKUserScript(source: "window.__tgNative = true;",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        configuration.websiteDataStore = .nonPersistent()
        configuration.applicationNameForUserAgent = "TollGateDesktop"
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.uiDelegate = self; webView.navigationDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 800, height: 600),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "TollGate"
        window.contentView = FamilyShell(content: webView)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.tabbingMode = .disallowed
        let toolbar = NSToolbar(identifier: "TollGateFamilyToolbar")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        toolbar.centeredItemIdentifier = .init("toolbar.magnet")
        window.toolbar = toolbar
        window.toolbarStyle = .unifiedCompact
        window.titleVisibility = .hidden
        let area = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame ?? window.frame
        let available = window.contentRect(forFrameRect: area).size
        window.setContentSize(FamilyLayout.startupSize(requested: NSSize(width: 1360, height: 780),
                                                       available: available, divider: 1))
        window.contentMinSize = NSSize(width: min(FamilyLayout.minWindowWidth, available.width),
                                       height: min(FamilyLayout.minWindowHeight, available.height))
        let initialFrame = FamilyWindowMagnet.centeredFrame(size: window.frame.size, in: area)
        let shared = FamilyWindowMagnet(window: window, initialFrame: initialFrame,
                                        hasPeers: FamilyWindowMagnet.hasRunningPeers())
        shared.onStateChange = { [weak self] _ in self?.pushMagnetState() }
        magnet = shared
        pushMagnetState()
        window.makeKeyAndOrderFront(nil)
        Task { await startBackendAndLoad() }
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationDidBecomeActive(_ notification: Notification) {
        (window?.contentView as? FamilyShell)?.products.refreshInstallations()
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, .init("toolbar.magnet"), .flexibleSpace,
         .init("toolbar.settings"), .init("toolbar.sidebar"), .init("toolbar.inspector")]
    }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }
    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let item = NSToolbarItem(itemIdentifier: id)
        item.target = self
        item.autovalidates = false
        let symbol: String
        switch id.rawValue {
        case "toolbar.sidebar":
            symbol = "sidebar.left"
            item.label = text("Anbieter ein- oder ausblenden", "Toggle providers")
            item.action = #selector(toggleLeft)
        case "toolbar.inspector":
            symbol = "sidebar.right"
            item.label = text("Details ein- oder ausblenden", "Toggle details")
            item.action = #selector(toggleRight)
        case "toolbar.settings":
            symbol = "gearshape"
            item.label = text("Einstellungen", "Settings")
            item.action = #selector(toggleSettings)
        case "toolbar.magnet":
            item.label = text("Fenstermagnet", "Window magnet")
            let button = NSButton(image: FamilyWindowMagnet.icon, target: self, action: #selector(toggleMagnet))
            button.bezelStyle = .toolbar
            button.setButtonType(.pushOnPushOff)
            magnetButton = button
            item.view = button
            return item
        default: return nil
        }
        item.image = NSImage(systemSymbolName: symbol, accessibilityDescription: item.label)
        item.toolTip = item.label
        item.isEnabled = false
        workspaceItems.append(item)
        return item
    }

    @objc private func toggleMagnet() { magnet?.toggle() }
    @objc private func toggleLeft() { workspaceAction("document.getElementById('toggleLeft').click()") }
    @objc private func toggleRight() { workspaceAction("document.getElementById('toggleRight').click()") }
    @objc private func toggleSettings() { workspaceAction("document.querySelector('#settings summary').click()") }
    private func workspaceAction(_ script: String) {
        guard backend?.isRunning == true, origin?.permits(webView.url) == true,
              webView.url?.path == "/workspace" else { return }
        webView.evaluateJavaScript(script, completionHandler: nil)
    }

    func startBackendAndLoad() async {
        guard let runtime = NativeBackendRuntime(resources: Bundle.main.resourceURL) else {
            loadErrorPage(text("Konfiguriertes Python fehlt. Siehe native/macos/README.md.", "Configured Python is missing. See native/macos/README.md.")); return
        }
        // These are separate, bounded startup phases. Never retry a failed launch.
        let startupTimeout: TimeInterval = 20
        switch await runtime.prerequisites(timeout: startupTimeout) {
        case .ready: break
        case .timedOut:
            loadErrorPage(text("Die Python-Prüfung hat nach 20 Sekunden das Zeitlimit erreicht.",
                               "The Python check timed out after 20 seconds.")); return
        case .failed:
            loadErrorPage(text("Python-Abhängigkeiten fehlen; kein automatischer Installationsversuch.", "Python dependencies are missing; no automatic installation attempted.")); return
        }
        guard !terminating else { return }
        do {
            let owned = try runtime.launch(), process = owned.process
            backend = process
            if await owned.confirm(timeout: startupTimeout, whileWanted: { !self.terminating }) {
                origin = DashboardOrigin(port: owned.port)
                webView.load(URLRequest(url: URL(string: owned.origin + "/workspace")!))
            } else if owned.dataInUse {
                loadErrorPage(text("Eine andere native TollGate-Instanz verwendet diesen Datenordner.",
                                   "Another native TollGate instance is using this data folder."))
            } else if process.isRunning && !terminating {
                process.terminate()
                loadErrorPage(text("Der lokale TollGate-Dienst war nach 20 Sekunden noch nicht bereit.",
                                   "The local TollGate service timed out after 20 seconds."))
            } else if !terminating {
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
        let enabled = magnet?.state?.enabled == true
        magnetButton?.isEnabled = magnet?.state != nil
        magnetButton?.state = enabled ? .on : .off
        magnetButton?.contentTintColor = enabled ? Palette.hex("7bdaa7") : .secondaryLabelColor
        magnetButton?.toolTip = enabled ? text("Fenstermagnet ausschalten", "Disable window magnet")
                                        : text("Fenstermagnet einschalten", "Enable window magnet")
        magnetButton?.setAccessibilityLabel(text("Fenstermagnet", "Window magnet"))
        guard backend?.isRunning == true, let origin, origin.permits(webView.url) else { return }
        webView.evaluateJavaScript("window.__tgMagnet && window.__tgMagnet(\(enabled));", completionHandler: nil)
    }
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        if view === webView {
            for item in workspaceItems { item.isEnabled = view.url?.path == "/workspace" }
            pushMagnetState()
        }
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

// Claim the desktop before launching its backend, including from another copy.
@MainActor
private func claimDesktop() throws -> Int32 {
    let root = try FileManager.default.url(for: .applicationSupportDirectory,
        in: .userDomainMask, appropriateFor: nil, create: true)
        .appendingPathComponent("KiraBridge Family/TollGate", isDirectory: true)
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    let fd = open(root.appendingPathComponent("desktop.lock").path,
                  O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0o600)
    guard fd >= 0 else { exit(1) }
    let owns = flock(fd, LOCK_EX | LOCK_NB) == 0
    if !owns && errno != EWOULDBLOCK { exit(1) }
    if let id = Bundle.main.bundleIdentifier,
       let other = NSRunningApplication.runningApplications(withBundleIdentifier: id)
        .first(where: { !$0.isTerminated && $0.processIdentifier != getpid() &&
            (!owns || $0.isFinishedLaunching) }) {
        other.unhide()
        _ = other.activate(options: [.activateIgnoringOtherApps])
        exit(0)
    }
    guard owns else { exit(0) }
    return fd
}

MainActor.assumeIsolated {
    guard let owner = try? claimDesktop() else { exit(1) }
    defer { close(owner) }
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
