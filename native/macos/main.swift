// Native display host. No budget, stop, provider or OS-permission grants.
import Cocoa
import SwiftUI
import Darwin
import UniformTypeIdentifiers

@MainActor
final class TollGateHost: NSObject, NSApplicationDelegate, NSWindowDelegate, NSToolbarDelegate {
    var window: NSWindow!
    let desk = Desk()
    var backend: Process?
    var terminating = false
    private weak var magnetButton: NSButton?
    var magnet: FamilyWindowMagnet?
    var english: Bool { Locale.preferredLanguages.first?.hasPrefix("de") != true }
    func text(_ de: String, _ en: String) -> String { english ? en : de }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let menu = NSMenu(), item = NSMenuItem(), appMenu = NSMenu()
        menu.addItem(item)
        appMenu.addItem(withTitle: text("TollGate beenden", "Quit TollGate"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.submenu = appMenu; NSApp.mainMenu = menu
        let edit = NSMenuItem(), actions = NSMenu(title: "Edit")
        menu.addItem(edit); edit.submenu = actions
        for (name, action, key) in [("Cut","cut:","x"),("Copy","copy:","c"),("Paste","paste:","v"),("Select All","selectAll:","a")] {
            actions.addItem(withTitle: name, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 800, height: 600),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "TollGate"
        window.contentView = NSHostingView(rootView: Workspace(desk: desk))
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
        window.setContentSize(NSSize(width: min(1360, available.width), height: min(780, available.height)))
        window.contentMinSize = NSSize(width: min(820, available.width), height: min(600, available.height))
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
        item.isEnabled = true
        return item
    }

    @objc private func toggleMagnet() { magnet?.toggle() }
    @objc private func toggleLeft() { desk.toggle(left: true) }
    @objc private func toggleRight() { desk.toggle(left: false) }
    @objc private func toggleSettings() { desk.settings.toggle() }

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
                desk.backend = owned
                desk.refresh()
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
    func loadErrorPage(_ text: String) { desk.failure = text }

    func pushMagnetState() {
        let enabled = magnet?.state?.enabled == true
        magnetButton?.isEnabled = magnet?.state != nil
        magnetButton?.state = enabled ? .on : .off
        magnetButton?.contentTintColor = enabled ? NSColor.systemGreen : .secondaryLabelColor
        magnetButton?.toolTip = enabled ? text("Fenstermagnet ausschalten", "Disable window magnet")
                                        : text("Fenstermagnet einschalten", "Enable window magnet")
        magnetButton?.setAccessibilityLabel(text("Fenstermagnet", "Window magnet"))
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window?.makeKeyAndOrderFront(nil); return true
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool { sender.orderOut(nil); return false }
    func applicationWillTerminate(_ notification: Notification) {
        terminating = true; desk.backend = nil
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
