// Shared AppKit controls and header, KiraBridge a3060fb0.
// Artwork is read from TollGate's pinned appbar manifest, plus the Family KirOS icon.
import AppKit
import CoreImage

enum Palette {
    static func adaptive(_ dark: String, _ light: String) -> NSColor {
        NSColor(name: nil) { appearance in
            hex(appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light)
        }
    }

    static func hex(_ s: String) -> NSColor {
        let v = UInt64(s, radix: 16) ?? 0
        return NSColor(srgbRed: Double((v >> 16) & 255) / 255, green: Double((v >> 8) & 255) / 255,
                       blue: Double(v & 255) / 255, alpha: 1)
    }

    static let wordmark = adaptive("ffffff", "17191f")
    static let brand = hex("e77745")
}

enum FamilyLayout {
    // Columns (NSSplitViewController)
    static let sidePanelWidth: CGFloat = 292
    static let mainMin: CGFloat = 670
    static let minWindowWidth: CGFloat = 820
    static let minWindowHeight: CGFloat = 600
    static let headerHeight: CGFloat = 100
    static let headerGap: CGFloat = 12
    static let productNameWidth: CGFloat = 110
    static let wordmarkSize: CGFloat = 28
    static let tabBarHeight: CGFloat = 34

    /// Startup content size of the primary window (Build 4 reference): the requested size,
    /// widened so both side panels fit next to the center, bounded by the usable display area.
    static func startupSize(requested: NSSize, available: NSSize, divider: CGFloat,
                            panelWidth: CGFloat = sidePanelWidth) -> NSSize {
        let bothPanelsWidth = 2 * panelWidth + mainMin + 2 * divider
        return NSSize(width: min(available.width, max(requested.width, bothPanelsWidth)),
                      height: min(available.height, requested.height))
    }
    // Controls
    static let buttonHeight: CGFloat = 28, fieldHeight: CGFloat = 25
    static let rowHeight: CGFloat = 29, rowPitch: CGFloat = 34
    static let pad: CGFloat = 16
}

final class CompactActionButton: NSButton {
    var selectedBorder: NSColor? { didSet { needsDisplay = true } }
    private var hovering = false
    private var hoverArea: NSTrackingArea?
    private static let normal = Palette.adaptive("25282e", "dce1e8")
    private static let hover = Palette.adaptive("353940", "c3cad4")
    private static let outline = Palette.adaptive("808996", "687381")
    private static let focus = Palette.adaptive("edf0f4", "174ea6")

    override func draw(_ dirtyRect: NSRect) {
        let bezel = NSBezierPath(roundedRect: bounds.insetBy(dx: 0.5, dy: 0.5), xRadius: 5, yRadius: 5)
        let fill = isEnabled && (hovering || cell?.isHighlighted == true) ? Self.hover : Self.normal
        let base = selectedBorder == nil ? fill : fill.blended(withFraction: 0.18, of: Palette.brand) ?? fill
        (isEnabled ? base : base.withAlphaComponent(0.45)).setFill()
        bezel.fill()
        (selectedBorder ?? (isEnabled ? Self.outline : Self.outline.withAlphaComponent(0.45))).setStroke()
        bezel.stroke()
        super.draw(dirtyRect)
        if isEnabled && window?.firstResponder === self {
            Self.focus.setStroke()
            let ring = NSBezierPath(roundedRect: bounds.insetBy(dx: 2, dy: 2), xRadius: 4, yRadius: 4)
            ring.lineWidth = 2; ring.stroke()
        }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let hoverArea { removeTrackingArea(hoverArea) }
        let area = NSTrackingArea(rect: bounds, options: [.mouseEnteredAndExited, .inVisibleRect, .activeInKeyWindow],
                                  owner: self, userInfo: nil)
        addTrackingArea(area); hoverArea = area
    }
    override func mouseEntered(with event: NSEvent) { hovering = true; needsDisplay = true }
    override func mouseExited(with event: NSEvent) { hovering = false; needsDisplay = true }
    override func becomeFirstResponder() -> Bool { needsDisplay = true; return super.becomeFirstResponder() }
    override func resignFirstResponder() -> Bool { needsDisplay = true; return super.resignFirstResponder() }
}

/// UI metadata only. No collector, process or transport state is inferred.
final class ProductHeaderView: NSStackView {
    static let names = ["KiraBridge", "ThreadDesk", "4AllPass", "TollGate", "Agent Authority", "KirOS"]
    private let ids = ["kirabridge", "threaddesk", "4allpass", "tollgate", "agent-authority", "kiros"]
    private let activeProductID = "tollgate"
    static let targetSize: CGFloat = 44
    static let targetSpacing: CGFloat = 4
    var requiredWidth: CGFloat {
        CGFloat(ids.count) * Self.targetSize + CGFloat(ids.count - 1) * Self.targetSpacing
    }
    private var selfIndex: Int { ids.firstIndex(of: activeProductID) ?? 0 }
    var nameRowWidth: CGFloat {
        CGFloat(ids.count) * FamilyLayout.productNameWidth + CGFloat(ids.count - 1) * Self.targetSpacing
    }
    /// CIColorControls at zero saturation; not-installed products render gray.
    static func grayscale(_ image: NSImage) -> NSImage? {
        guard let tiff = image.tiffRepresentation, let input = CIImage(data: tiff),
              let filter = CIFilter(name: "CIColorControls", parameters: [
                  kCIInputImageKey: input, kCIInputSaturationKey: 0.0,
              ]), let output = filter.outputImage else { return nil }
        guard let bitmap = CIContext().createCGImage(output, from: output.extent) else { return nil }
        return NSImage(cgImage: bitmap, size: image.size)
    }

    private var buttons: [ProductIconButton] = []
    let nameRow = NSStackView()
    private var nameButtons: [CompactActionButton] = []

    init() {
        super.init(frame: .zero)
        orientation = .horizontal; alignment = .centerY; spacing = Self.targetSpacing
        wantsLayer = true; layer?.backgroundColor = NSColor.clear.cgColor
        edgeInsets = NSEdgeInsets(top: 0, left: 0, bottom: 0, right: 0)
        nameRow.orientation = .horizontal
        nameRow.distribution = .fillEqually
        nameRow.spacing = Self.targetSpacing
        let assets = ProductHeaderAssetManifest.load()?.files ?? []
        for index in ids.indices {
            let button = ProductIconButton(title: "", target: self, action: #selector(openProduct(_:)))
            button.identifier = NSUserInterfaceItemIdentifier(ids[index])
            button.tag = index; button.isBordered = false; button.focusRingType = .exterior

            if ids[index] == "kiros" {
                button.crop = NSRect(x: 0, y: 0, width: 256, height: 256)
                button.original = productHeaderResourceURL("KirOS", extension: "png").flatMap { NSImage(contentsOf: $0) }
                button.original?.size = NSSize(width: 256, height: 256)
            } else if let asset = assets.first(where: { $0.appId == ids[index] }), asset.viewport.count == 4,
               asset.viewport.allSatisfy({ $0.isFinite && $0 >= 0 }), asset.viewport[2] > 0, asset.viewport[3] > 0,
               let url = productHeaderResourceURL(asset.file, extension: nil) {
                button.crop = NSRect(x: asset.viewport[0], y: asset.viewport[1],
                                     width: asset.viewport[2], height: asset.viewport[3])
                button.original = NSImage(contentsOf: url)
                button.original?.size = NSSize(width: 256, height: 256)
            }
            button.translatesAutoresizingMaskIntoConstraints = false
            NSLayoutConstraint.activate([button.widthAnchor.constraint(equalToConstant: Self.targetSize),
                                         button.heightAnchor.constraint(equalToConstant: Self.targetSize)])
            addArrangedSubview(button); buttons.append(button)
            let name = CompactActionButton(title: Self.names[index], target: self, action: #selector(openProduct(_:)))
            name.tag = index
            name.isBordered = false
            name.font = .systemFont(ofSize: 12, weight: .medium)
            name.focusRingType = .none
            name.cell?.lineBreakMode = .byTruncatingTail
            nameRow.addArrangedSubview(name)
            name.heightAnchor.constraint(equalToConstant: FamilyLayout.fieldHeight).isActive = true
            nameButtons.append(name)
        }
        selectProduct(ids[selfIndex])
        refreshInstallations()
    }

    required init?(coder: NSCoder) { nil }

    func installation(_ index: Int) -> URL? {
        let path = URL(fileURLWithPath: "/Applications").appendingPathComponent(Self.names[index] + ".app")
        return Bundle(url: path)?.bundleIdentifier == FamilyWindowMagnet.bundleIDs[ids[index]] ? path : nil
    }

    func refreshInstallations() {
        for index in buttons.indices {
            let present = index == selfIndex || installation(index) != nil || !FamilyWindowMagnet.runningOwners(ids[index]).isEmpty
            buttons[index].isInstalled = present
            for button in [buttons[index] as NSButton, nameButtons[index]] {
                button.isEnabled = present
                button.toolTip = Self.names[index] + (present ? "" :
                    (Locale.preferredLanguages.first?.hasPrefix("de") == true ? " · Nicht installiert" : " · Not installed"))
                button.setAccessibilityLabel(Self.names[index])
                button.setAccessibilityHelp(button.toolTip)
            }
        }
    }

    func selectProduct(_ id: String) {
        for (index, button) in buttons.enumerated() {
            let selected = ids[index] == id
            button.setAccessibilityValue(selected ? 1 : 0)
            nameButtons[index].selectedBorder = selected ? Palette.brand : nil
            nameButtons[index].font = .systemFont(ofSize: 12, weight: selected ? .bold : .medium)
            nameButtons[index].setAccessibilityValue(selected ? 1 : 0)
        }
    }

    @objc private func openProduct(_ button: NSButton) {
        guard ids.indices.contains(button.tag), button.tag != selfIndex else { return }
        let index = button.tag
        guard let url = installation(index) ?? FamilyWindowMagnet.runningOwners(ids[index]).first?.bundleURL else {
            refreshInstallations()
            return
        }
        FamilyWindowMagnet.focus(ids[index], preferredBundle: url) { ok in
            if !ok { NSSound.beep() }
        }
    }
}

private final class ProductIconButton: NSButton {
    var original: NSImage?
    var crop = NSRect.zero
    var isInstalled = true { didSet { gray = nil; needsDisplay = true } }
    private var gray: NSImage?
    override var acceptsFirstResponder: Bool { true }
    override func becomeFirstResponder() -> Bool {
        let accepted = super.becomeFirstResponder()
        if accepted { needsDisplay = true }
        return accepted
    }
    override func resignFirstResponder() -> Bool {
        let accepted = super.resignFirstResponder(); needsDisplay = true; return accepted
    }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 36 || event.keyCode == 49 { performClick(nil) } else { super.keyDown(with: event) }
    }
    override func draw(_ dirtyRect: NSRect) {
        let frame = NSRect(x: 3, y: 3, width: 38, height: 38)
        var icon = original
        if !isInstalled, let original {
            if gray == nil { gray = ProductHeaderView.grayscale(original) }
            icon = gray ?? original
        }
        if let icon, crop.width > 0, crop.height > 0 {
            let scale = 32 / max(crop.width, crop.height)
            let target = NSRect(x: frame.midX - crop.width * scale / 2, y: frame.midY - crop.height * scale / 2,
                                width: crop.width * scale, height: crop.height * scale)
            let source = NSRect(x: crop.minX, y: 256 - crop.maxY, width: crop.width, height: crop.height)
            icon.draw(in: target, from: source, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
        }
        if window?.firstResponder === self {
            NSColor.labelColor.setStroke()
            let focus = NSBezierPath(rect: bounds.insetBy(dx: 1, dy: 1)); focus.lineWidth = 2; focus.stroke()
        }
        if isHighlighted { NSColor(calibratedWhite: 1, alpha: 0.12).setFill(); bounds.fill() }
    }
}

// Consume the pinned shared manifest, rather than maintaining a second set of crop rectangles.
struct ProductHeaderAssetManifest: Decodable {
    struct Asset: Decodable {
        let appId: String
        let file: String
        let sha256: String
        let viewport: [Double]
    }
    let version: String
    let files: [Asset]
    static func load() -> ProductHeaderAssetManifest? {
        guard let url = productHeaderResourceURL("networkpunkt-appbar-assets", extension: "json"),
              let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(Self.self, from: data)
    }
}

func productHeaderResourceURL(_ name: String, extension ext: String?) -> URL? {
    // Packaged apps must resolve their own resources; there is no SwiftPM resource bundle here.
    Bundle.main.url(forResource: name, withExtension: ext, subdirectory: name == "KirOS" ? nil : "backend/src/tollgate/static/np")
}

// MARK: FamilyHeader.swift

final class FamilyWordmark: NSView {
    private let title: NSAttributedString

    override init(frame: NSRect) {
        let font = NSFont.systemFont(ofSize: FamilyLayout.wordmarkSize, weight: .bold)
        let text = NSMutableAttributedString(string: "Toll", attributes: [
            .foregroundColor: Palette.wordmark, .font: font])
        text.append(NSAttributedString(string: "Gate", attributes: [
            .foregroundColor: Palette.brand, .font: font]))
        title = text
        super.init(frame: frame)
        setAccessibilityElement(true)
        setAccessibilityRole(.staticText)
        setAccessibilityLabel(title.string)
    }

    required init?(coder: NSCoder) { nil }
    override var isFlipped: Bool { true }
    override var intrinsicContentSize: NSSize {
        let size = title.size()
        return NSSize(width: ceil(size.width), height: ceil(size.height))
    }

    override func draw(_ dirtyRect: NSRect) { title.draw(at: .zero) }
}

final class FamilyShell: NSView {
    let products = ProductHeaderView()
    let versionLabel: NSTextField = {
        let version = (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String)?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let label = NSTextField(labelWithString: version.isEmpty ? "" : "v" + version)
        label.isHidden = version.isEmpty
        label.font = .systemFont(ofSize: 11)
        label.textColor = .secondaryLabelColor
        label.lineBreakMode = .byTruncatingTail
        label.toolTip = label.stringValue
        label.setAccessibilityIdentifier("family.productVersion")
        return label
    }()
    private let wordmark = FamilyWordmark(frame: .zero)
    let content: NSView
    override var isFlipped: Bool { true }

    init(content: NSView) {
        self.content = content
        super.init(frame: .zero)
        [wordmark, versionLabel, products, products.nameRow, content].forEach { addSubview($0) }
    }
    required init?(coder: NSCoder) { nil }
    override func layout() {
        super.layout()
        let gap = FamilyLayout.headerGap, height = FamilyLayout.headerHeight
        let size = wordmark.intrinsicContentSize
        wordmark.frame = NSRect(x: FamilyLayout.pad, y: gap,
                                width: size.width, height: size.height)
        versionLabel.frame = NSRect(x: wordmark.frame.minX, y: wordmark.frame.maxY + 1,
                                    width: bounds.midX - products.requiredWidth / 2 - gap - FamilyLayout.pad, height: 14)
        let icons = products.requiredWidth, names = products.nameRowWidth
        products.frame = NSRect(x: (bounds.width-icons)/2, y: gap, width: icons, height: ProductHeaderView.targetSize)
        products.nameRow.frame = NSRect(x: (bounds.width-names)/2, y: products.frame.maxY+gap,
                                        width: names, height: FamilyLayout.fieldHeight)
        content.frame = NSRect(x: 0, y: height, width: bounds.width, height: max(0, bounds.height-height))
    }
}
