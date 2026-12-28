import SwiftUI

private let brand = Color(red: 0.91, green: 0.47, blue: 0.27)
private extension View {
    func surface() -> some View {
        padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(FamilyPalette.raised.opacity(0.65), in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(FamilyPalette.border).allowsHitTesting(false))
    }
}
private struct TabStyle: ButtonStyle {
    let selected: Bool
    let small: Bool
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 12, weight: .medium))
            .padding(.horizontal, small ? 4 : 9).frame(minHeight: 27)
            .background(configuration.isPressed ? FamilyPalette.border : (selected ? brand.opacity(0.19) : FamilyPalette.raised))
            .clipShape(RoundedRectangle(cornerRadius: 5))
            .overlay(RoundedRectangle(cornerRadius: 5).stroke(selected ? brand.opacity(0.65) : FamilyPalette.edge))
            .contentShape(Rectangle())
    }
}

private extension Panel {
    func hint(_ en: Bool) -> String {
        switch self {
        case .dashboard: return en ? "Open today’s costs, activity, protection and budgets." : "Tageskosten, Aktivität, Schutz und Budgets auf einen Blick."
        case .history: return en ? "Review measured and estimated daily or monthly costs." : "Erfasste und geschätzte Kosten pro Tag oder Monat anzeigen."
        case .usage: return en ? "Check account credit and quotas." : "Guthaben und Kontingente der Konten prüfen."
        case .budget: return en ? "Review spending limits, usage and warnings." : "Ausgabenlimits, Verbrauch und Warnungen prüfen."
        case .compare: return en ? "Compare providers and cost per success." : "Anbieter und Kosten je erfolgreichem Auftrag vergleichen."
        case .overview: return en ? "Check protection, activity and rejected requests." : "Schutzstatus, Aktivität und abgelehnte Anfragen prüfen."
        case .agents: return en ? "Review and edit each agent’s limits." : "Limits einzelner Agenten prüfen und bearbeiten."
        case .providers: return en ? "Check availability, response times and circuit breakers." : "Verfügbarkeit, Antwortzeiten und Schutzschalter prüfen."
        case .proof: return en ? "View resilience and prepare an outage test." : "Belastbarkeit prüfen und einen Ausfalltest vorbereiten."
        case .audit: return en ? "Inspect the event log and filter denials." : "Ereignisprotokoll ansehen und Ablehnungen filtern."
        }
    }
}

struct Workspace: View {
    @ObservedObject var desk: Desk
    @State private var key = ""
    @State private var leftFilm = false
    @State private var rightFilm = false
    @State private var show = false
    @State private var provider = "opencode_zen"
    @State private var editing: Row?
    @AppStorage("tg.expert") private var expert = false
    @AppStorage("tg.leftWidth") private var leftWidth = 292.0
    @AppStorage("tg.rightWidth") private var rightWidth = 292.0
    @State private var dragging: CGFloat?
    private func t(_ de: String, _ en: String) -> String { desk.t(de,en) }
    private var data: Row { desk.data }
    private var control: Row { desk.control }
    private var focus: Selection? { desk.selection }
    private var controlPanel: Bool { desk.panel.rawValue >= Panel.overview.rawValue }

    var body: some View {
        VStack(spacing: 0) {
            FamilyHeader(local: desk.local, server: desk.server, busy: desk.busy || desk.writing, reload: desk.refresh)
            Divider()
            bar
            Divider()
            GeometryReader { geo in
                let compact = geo.size.width < 950
                let left = desk.left && (!compact || desk.preferLeft || !desk.right)
                let right = desk.right && (!compact || !desk.preferLeft || !desk.left)
                let cap = min(390, (geo.size.width - 436) / (left && right ? 2 : 1))
                HStack(spacing: 0) {
                    if left { sidebar(true).frame(width: min(leftWidth,cap)); handle(true) }
                    center.frame(maxWidth: .infinity, maxHeight: .infinity)
                    if right { handle(false); sidebar(false).frame(width: min(rightWidth,cap)) }
                }.onAppear { desk.compact = compact }.onChange(of:compact) { desk.compact = $0 }
            }
            Divider()
            footer
        }
        .background(FamilyPalette.surface)
        .tint(brand)
        .sheet(isPresented: $desk.settings) { preferences }
        .sheet(isPresented: $show) { Showbox(section: "story").frame(width: 760,height: 540) }
        .sheet(isPresented: Binding(get: { editing != nil }, set: { if !$0 { editing = nil } })) {
            if let row = editing { Protection(desk: desk, row: row) }
        }
        .alert(desk.change?.title ?? "", isPresented: Binding(
            get: { desk.change != nil }, set: { if !$0 { desk.change = nil } }
        ), presenting: desk.change) { change in
            Button(t("Bestätigen","Confirm")) { desk.submit(change) }
                .help(t("Angezeigte Aktion ausführen","Run the displayed action"))
            Button(t("Abbrechen","Cancel"), role: .cancel) {}
                .help(t("Schließen, ohne die Aktion auszuführen","Close without running the action"))
        }
        .onReceive(Timer.publish(every: 60, on: .main, in: .common).autoconnect()) { _ in
            if !desk.busy && !desk.writing && desk.backend != nil { desk.refresh() }
        }
    }

    private func handle(_ left: Bool) -> some View {
        Divider().frame(width: 7).contentShape(Rectangle())
            .onHover { inside in if inside { NSCursor.resizeLeftRight.push() } else { NSCursor.pop() } }
            .gesture(DragGesture(coordinateSpace: .global).onChanged { value in
                if dragging == nil { dragging = left ? leftWidth : rightWidth }
                let width = min(390,max(245,(dragging ?? 292) + value.translation.width * (left ? 1 : -1)))
                if left { leftWidth = width } else { rightWidth = width }
            }.onEnded { _ in dragging = nil })
    }

    private func openPanel(_ panel: Panel) {
        desk.panel = panel
        desk.refresh()
    }

    private func tabs(_ small: Bool) -> some View {
        HStack(spacing: small ? 3 : 5) {
            ForEach([Panel.dashboard] + Panel.allCases.filter { $0 != .dashboard }, id: \.self) { panel in
                if panel == .overview { Divider().frame(height: 22) }
                Button(panel.name(desk.en)) { openPanel(panel) }
                    .buttonStyle(TabStyle(selected: panel == desk.panel, small: small))
                    .accessibilityLabel(panel.name(desk.en))
                    .help(panel.hint(desk.en))
                    .keyboardShortcut(KeyEquivalent(Character(String((panel.rawValue + 1) % 10))), modifiers: .option)
            }
        }
        .fixedSize(horizontal: true, vertical: false)
    }

    private var bar: some View {
        ViewThatFits(in: .horizontal) {
            tabs(false)
            tabs(true)
            ScrollView(.horizontal) { tabs(true) }
        }
        .frame(maxWidth: .infinity, alignment: .center)
        .padding(.horizontal, 40)
        .overlay(alignment: .trailing) {
            Button { show = true } label: { Image(systemName: "play.rectangle") }
                .accessibilityLabel("Showbox")
                .help(t("Showbox mit Geschichten und Filmen öffnen.","Open Showbox stories and films."))
                .padding(.trailing, 12)
        }
        .frame(height: 34)
    }

    private var footer: some View {
        let s = desk.status
        let counts = [s.str("models") + t(" Modelle"," models"),s.str("prices") + t(" Preise"," prices"),"Rev " + s.str("rev")].joined(separator: " · ")
        let age = s.yes("synced") ? s.str("age_s")+" s" : t("unbekannt","unknown")
        return HStack {
            if desk.busy || desk.writing { ProgressView().controlSize(.small) }
            Text(counts)
            Spacer()
            Text(t("Serverabgleich","Server sync") + " · " + age)
            if s.yes("stale_warning") { Text(t("Veraltet","Stale")).foregroundStyle(.orange) }
            Button(t("Abgleichen","Sync now")) { desk.submit(Change(title:"Sync",path:"provider-data/sync",body:[:])) }.help(t("Modelle und Preise mit dem Server abgleichen.","Sync models and prices with the server."))
                .disabled(desk.backend == nil || desk.writing)
        }.font(.caption).lineLimit(1).padding(.horizontal,14).frame(height: 37)
    }

    private var preferences: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text(t("Einstellungen","Settings")).font(.title2.bold())
            Picker("Sprache / Language", selection: $desk.en) {
                Text("Deutsch").tag(false); Text("English").tag(true)
            }.pickerStyle(.segmented).help(t("Sprache der Oberfläche wählen","Select the interface language"))
            Toggle(t("Expertenansicht · technische Felder","Expert view · technical fields"), isOn:$expert).help(t("Technische Datenfelder ein- oder ausblenden","Show or hide technical fields"))
            Toggle("Showbox · " + t("links","left"),isOn:$desk.showLeft).help(t("Showbox in dieser Seitenleiste anbieten","Offer Showbox in this sidebar"))
            Toggle("Showbox · " + t("rechts","right"),isOn:$desk.showRight).help(t("Showbox in dieser Seitenleiste anbieten","Offer Showbox in this sidebar"))
            SecureField(t("Consumer-Schlüssel","Consumer key"),text:$key)
            Text(t("Gilt nur für diese Sitzung. Leer lassen, wenn kein Schlüssel erforderlich ist.","Session only. Leave blank if no key is required.")).foregroundStyle(.secondary)
            HStack {
                Link("GitHub",destination:URL(string:"https://github.com/landjunge/TollGate")!).help(t("Quellcode auf GitHub öffnen","Open the source on GitHub"))
                Link("Website",destination:URL(string:"https://landjunge.github.io/TollGate/")!).help(t("TollGate-Website im Browser öffnen","Open the TollGate website"))
                if let b = desk.backend, b.process.isRunning, let url = URL(string:b.origin+"/docs") { Link("API",destination:url).help(t("Lokale API-Dokumentation öffnen","Open local API documentation")) }
            }
            Divider()
            HStack {
                Button(t("Layout zurücksetzen","Reset layout")) {
                    leftWidth = 292; rightWidth = 292; leftFilm = false; rightFilm = false; desk.reset()
                }.help(t("Seitenleisten und Ansichten zurücksetzen","Reset sidebars and views"))
                Spacer()
                Button("OK") {
                    desk.data = [:]; desk.errors = [:]; desk.selection = nil
                    desk.key = key.trimmingCharacters(in:.whitespacesAndNewlines)
                    desk.settings = false; desk.result = [:]; desk.refresh()
                }.keyboardShortcut(.defaultAction).disabled(desk.writing).help(t("Einstellungen übernehmen und Daten neu laden","Apply settings and refresh data"))
            }
        }.padding(24).frame(width:440).background(FamilyPalette.surface).onAppear { key = desk.key }.onDisappear { key = "" }
    }

    private func sidebar(_ left: Bool) -> some View {
        let enabled = (left ? desk.showLeft : desk.showRight) && ProcessInfo.processInfo.environment["TOLLGATE_SHOWBOX_BASE_URL"] != ""
        let film = left ? $leftFilm : $rightFilm
        return VStack(spacing: 10) {
            if enabled {
                Picker("",selection:film) {
                    Text(left ? t("Anbieter","Providers") : "Details").tag(false)
                    Text("Showbox").tag(true)
                }.labelsHidden().pickerStyle(.segmented).help(t("Zwischen Seiteninhalt und Showbox wechseln","Switch between the sidebar and Showbox"))
            }
            if enabled && film.wrappedValue {
                Showbox(section:left ? "story" : "films",sidebar:true)
            } else if left { tree }
            else { ScrollView { details }.textSelection(.enabled) }
        }.padding(10).frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.top)
            .background(enabled && film.wrappedValue ? FamilyPalette.showbox : FamilyPalette.surface)
    }

    private var tree: some View {
        let models = Dictionary(grouping:data.rows("models")) { $0.str("provider_id") }
        let accounts = Dictionary(grouping:data.rows("accounts")) { $0.str("provider_id") }
        let names = Set(models.keys).union(accounts.keys).sorted()
        let query = desk.filter.trimmingCharacters(in:.whitespaces)
        return VStack(alignment:.leading) {
            Text(t("Katalog","Catalog")).font(.headline)
            TextField(t("Anbieter, Modell oder Konto","Provider, model or account"),text:$desk.filter)
            Button(t("Alle Anbieter","All providers")) { desk.select(nil) }.buttonStyle(.link).help(t("Anbieterauswahl aufheben","Clear provider selection"))
            ScrollView {
                LazyVStack(alignment:.leading,spacing:4) {
                    ForEach(names,id:\.self) { name in
                        let all = query.isEmpty || name.localizedCaseInsensitiveContains(query)
                        let list = (models[name] ?? []).filter { all || $0.str("model_id").localizedCaseInsensitiveContains(query) }
                        let accts = (accounts[name] ?? []).filter { all || $0.str("account_id").localizedCaseInsensitiveContains(query) }
                        if all || !list.isEmpty || !accts.isEmpty {
                            node(Selection(provider:name),name,"shippingbox",String(list.count))
                            ForEach(accts.indices,id:\.self) { i in
                                let a = accts[i]
                                node(Selection(provider:name,account:a.str("account_id")),a.str("account_id"),"person.crop.circle",a.str("access_kind"))
                            }
                            if focus?.provider == name || !query.isEmpty {
                                ForEach(list.indices,id:\.self) { i in
                                    let id = list[i].str("model_id")
                                    node(Selection(provider:name,model:id),id,"cpu",list[i].str("status") == "unknown" ? "?" : "")
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    private func node(_ item: Selection, _ name: String, _ icon: String, _ count: String) -> some View {
        Button {
            rightFilm = false; desk.select(item)
        } label: {
            HStack {
                Image(systemName:icon).foregroundStyle(brand)
                Text(name).lineLimit(1).truncationMode(.middle)
                Spacer(minLength:2)
                Text(count).font(.caption).foregroundStyle(.secondary)
            }.padding(6).background(brand.opacity(focus == item ? 0.18 : 0),in:RoundedRectangle(cornerRadius:6)).contentShape(Rectangle())
        }.buttonStyle(.plain).help(t("Details anzeigen für ","Show details for ") + name)
    }

    private var details: some View {
        LazyVStack(alignment:.leading,spacing:10) {
            if let s = focus {
                Text(s.provider).font(.title2.bold())
                if let id = s.account {
                    if let account = data.rows("accounts").first(where: { $0.str("account_id") == id }) {
                        facts(account,["account_id","access_kind","plan_id","enabled"])
                        facts(account.obj("plan"))
                        facts(account.obj("credential"),["ref","present"])
                    }
                    credit(id)
                } else {
                    if let model = s.model {
                        Text(model).bold()
                        if let row = data.rows("models").first(where: { $0.str("provider_id") == s.provider && $0.str("model_id") == model }) {
                            facts(row,["context_tokens","max_output_tokens","lifecycle_state","status","retire_on","successor"])
                        }
                    }
                    Text(t("Tarife","Prices")).font(.headline)
                    records(data.rows("prices"),["model_id","component","variant","amount","currency","unit","status","checked_at"])
                }
                quota
            } else {
                Text(t("Datenstand","Data status")).font(.headline)
                facts(desk.status,["models","prices","rev","synced","last_ok_at","stale_warning"])
                DisclosureGroup(t("Technische Details","Technical details")) { facts(desk.status) }
                    .help(t("Alle Katalogdaten ein- oder ausblenden","Show or hide all catalog data"))
                Text(t("Links Anbieter, Konto oder Modell auswählen, um Tarife und Limits zu sehen.","Select a provider, account or model for prices and limits.")).foregroundStyle(.secondary)
            }
        }
    }

    private var center: some View {
        ScrollView {
            LazyVStack(alignment:.leading,spacing:12) {
                HStack {
                    Text(desk.panel.name(desk.en)).font(.title.bold())
                    if desk.busy { ProgressView().controlSize(.small) }
                    Spacer()
                    if !controlPanel, let s = focus {
                        Button(s.provider + "  ×") { desk.select(nil) }.help(t("Anbieterauswahl aufheben","Clear provider selection"))
                    }
                }
                Text(desk.panel.hint(desk.en)).foregroundStyle(.secondary)
                if !desk.failure.isEmpty { Text(desk.failure).foregroundStyle(.red) }
                ForEach(desk.errors.keys.sorted(),id:\.self) { k in
                    Text(k + " · " + (desk.errors[k] ?? "")).foregroundStyle(.red)
                }
                if desk.status.str("last_error") != "—" { Text(desk.status.str("last_error")).foregroundStyle(.orange) }
                if !desk.result.isEmpty {
                    HStack { facts(desk.result); Button { desk.result = [:] } label: { Image(systemName:"xmark") }.help(t("Meldung ausblenden","Dismiss message")) }
                }
                if desk.backend != nil {
                    if desk.panel == .dashboard { dailyBoard } else if controlPanel { controlView } else { reports }
                } else if desk.failure.isEmpty { ProgressView() }
            }.padding(16).textSelection(.enabled)
        }.background(FamilyPalette.surface)
        // Each panel has its own lazy rows. Never recycle agent actions as provider controls.
        .id(desk.panel)
        .disabled(desk.writing)
    }

    private func metric(_ title: String, _ value: String, _ icon: String, _ target: Panel) -> some View {
        Button { openPanel(target) } label: {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Image(systemName: icon).foregroundStyle(brand)
                    Text(title).font(.subheadline.weight(.medium))
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
                }
                Text(value).font(.title2.bold()).monospacedDigit().lineLimit(1).minimumScaleFactor(0.65)
            }.surface().frame(minWidth: 168).contentShape(Rectangle())
        }.buttonStyle(.plain).help(target.name(desk.en) + " · " + target.hint(desk.en))
    }

    private var cards: [GridItem] { [GridItem(.adaptive(minimum: 285), spacing: 12, alignment: .top)] }

    @ViewBuilder private func metrics(_ summary: Row) -> some View {
        metric(t("Ausgaben","Spending"), summary["usd"] is NSNumber ? "$" + summary.str("usd") : "—", "dollarsign.circle", .history)
        metric(t("Aufrufe","Calls"), summary.str("calls"), "waveform.path.ecg", .overview)
        metric(t("Geschützte Agenten","Protected agents"), summary.str("consumers_protected"), "shield", .agents)
        metric(t("Fehler","Errors"), summary.str("errors"), "exclamationmark.triangle", .providers)
    }

    private func limitSummary(_ agent: Row) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack {
                Text(agent.str("consumer")).font(.headline)
                Spacer()
                if agent.yes("protected") { Image(systemName: "checkmark.shield").foregroundStyle(brand) }
            }
            if let limit = agent["max_usd_day"] as? Double, limit > 0, let used = agent["usd"] as? Double {
                Text("$" + agent.str("usd") + t(" von $"," of $") + agent.str("max_usd_day")).monospacedDigit()
                ProgressView(value: min(1,max(0,used/limit))).tint(used >= limit ? .red : brand)
            } else {
                Text(t("Kein Tagesbetrag verfügbar","Daily amount unavailable")).foregroundStyle(.secondary)
            }
        }.surface()
    }

    @ViewBuilder private var dailyBoard: some View {
        let summary = control.obj("summary")
        if !summary.isEmpty {
            HStack {
                Label(t("Heute","Today") + " · " + control.str("day"), systemImage: "calendar").font(.headline)
                Spacer()
                if summary.yes("frozen") {
                    Button(t("Gesperrt · Übersicht öffnen","Frozen · Open overview")) { openPanel(.overview) }
                        .help(Panel.overview.hint(desk.en))
                }
            }
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 10) { metrics(summary) }
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) { metrics(summary) }
            }

            let notes = control.rows("attention")
            if !notes.isEmpty {
                Text(t("Hinweise","Attention")).font(.headline)
                ForEach(notes.indices,id:\.self) { i in
                    Label(notes[i].str("message"), systemImage: notes[i].str("level") == "ok" ? "info.circle" : "exclamationmark.triangle")
                        .surface()
                }
            }
        }
        HStack {
            Text(t("Abrechnungsbudgets","Accounting budgets")).font(.headline)
            Spacer()
            Button(t("Alle Budgets","All budgets")) { openPanel(.budget) }.help(Panel.budget.hint(desk.en))
        }.padding(.top, 6)
        if let budgets = data["budget"] as? [Row] {
            if budgets.isEmpty { Text(t("Keine Abrechnungsbudgets eingerichtet","No budgets configured")).foregroundStyle(.secondary) }
            LazyVGrid(columns: cards, spacing: 12) {
                ForEach(budgets.prefix(4).indices, id: \.self) { i in budgetCard(budgets[i]) }
            }
        }
        let agents = control.rows("consumers")
        if !agents.isEmpty {
            Text(t("Tageslimits der Agenten","Agent daily limits")).font(.headline).padding(.top, 6)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 192), spacing: 10)], spacing: 10) {
                ForEach(agents.indices, id: \.self) { i in limitSummary(agents[i]) }
            }
        }
    }

    private func budgetState(_ row: Row) -> String {
        switch row.str("state") {
        case "exceeded": return t("Limit erreicht","Limit reached")
        case "warn": return t("Warnschwelle","Warning")
        case "ok": return t("Im Rahmen","Within budget")
        default: return row.str("state")
        }
    }

    private func budgetCard(_ r: Row) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(r.str("scope") == "global" ? t("Gesamtbudget","Global budget") : r.str("scope_id")).font(.headline)
            HStack {
                Text([r.str("scope"), r.str("window")].joined(separator: " · ")).foregroundStyle(.secondary)
                Spacer()
                Text(budgetState(r)).font(.caption.bold()).foregroundStyle(r.str("state") == "exceeded" ? Color.red : Color.primary)
            }
            if let limit = r["limit_microusd"] as? Double, limit > 0, let used = r["used_at_least_microusd"] as? Double {
                ProgressView(value:min(1,max(0,used/limit))).tint(used >= limit ? .red : brand)
            }
            values(r,["used_at_least_microusd","limit_microusd","unknown_events","mode"])
        }.surface()
    }

    private var quota: some View {
        Group {
            Text(t("Kontingente","Quotas")).font(.headline)
            records(data.rows("quota"),["metric","limit","window","used","remaining","reset_rule"])
        }
    }
    private func credit(_ id:String) -> some View {
        let row = data.obj("credit:"+id)
        return VStack(alignment:.leading) {
            Text(id).font(.headline)
            if row.yes("known") {
                values(row,["remaining_microusd","remaining_lower_microusd","certain","snapshot_quality","as_of"])
            } else { Text(t("Guthaben unbekannt","Credit unknown")).foregroundStyle(.secondary) }
        }
    }
    @ViewBuilder private var reports: some View {
        switch desk.panel {
        case .history:
            Picker("",selection:$desk.month) {
                Text(t("Tag","Day")).tag(false); Text(t("Monat","Month")).tag(true)
            }.labelsHidden().pickerStyle(.segmented).frame(width:180).onChange(of:desk.month) { _ in desk.refresh() }.help(t("Kosten nach Tag oder Monat gruppieren","Group costs by day or month"))
            records(data.rows("history"),["period","provider","events","firm_microusd","estimated_microusd","unknown_events","unknown_floor_microusd"])
        case .usage:
            let accounts = data.rows("accounts")
            if accounts.isEmpty { empty }
            LazyVGrid(columns: cards, spacing: 12) {
                ForEach(accounts.indices,id:\.self) { i in credit(accounts[i].str("account_id")).surface() }
            }
            if focus != nil { quota }
        case .budget:
            let rows = data.rows("budget")
            if rows.isEmpty { empty }
            LazyVGrid(columns: cards, spacing: 12) {
                ForEach(rows.indices,id:\.self) { i in budgetCard(rows[i]) }
            }
        case .compare:
            records(data.rows("providers"),["provider","events","firm_microusd","unknown_events","list_input_per_1M_usd"])
            Text(t("Kosten je Erfolg","Cost per success")).font(.headline)
            records(data.rows("tasks"),["provider","model","tasks","succeeded","success_rate","cost_per_success_microusd"])
        default: EmptyView()
        }
    }

    @ViewBuilder private var controlView: some View {
        switch desk.panel {
        case .overview:
            Text(control.str("headline")).font(.headline)
            let freeze = control.obj("freeze")
            if freeze.yes("frozen") {
                facts(freeze)
                Button(t("Sperre aufheben","Unfreeze")) {
                    desk.change = Change(title:t("Zulassung wieder freigeben?","Resume admission?"),path:"freeze",body:["frozen":false])
                }.help(t("Nach Bestätigung wieder Anfragen zulassen","Resume admission after confirmation"))
            }
            Button(t("Agent schützen","Protect agent")) { editing = [:] }.help(t("Limits für einen neuen Agenten festlegen","Set limits for a new agent"))
            LazyVGrid(columns: cards, spacing: 12) {
                VStack(alignment: .leading) {
                    Text(t("Schutz","Protection")).font(.headline)
                    values(control.obj("protection_summary"), [])
                }.surface()
                VStack(alignment: .leading) {
                    Text(t("Betrieb","Operations")).font(.headline)
                    values(control.obj("summary"), [])
                }.surface()
            }
            ForEach(["attention","activity","recent_denies","discovered_agents"],id:\.self) { name in
                if !control.rows(name).isEmpty {
                    Text(label(name)).font(.headline)
                    records(control.rows(name))
                }
            }
            facts(data.obj("certificate"),["overall","resilience_score","headline"])
        case .agents:
            Button(t("Agent schützen","Protect agent")) { editing = [:] }.help(t("Limits für einen neuen Agenten festlegen","Set limits for a new agent"))
            let agents = control.rows("consumers")
            if agents.isEmpty { empty }
            LazyVGrid(columns: cards, spacing: 12) {
                ForEach(agents.indices,id:\.self) { i in
                    VStack(alignment: .leading, spacing: 10) {
                        let agent = agents[i]
                        let name = agent.str("consumer")
                        Text(name).font(.headline)
                        HStack {
                            Button(t("Limits bearbeiten","Edit limits")) { editing = agent }.help(t("Geld- und Aufruflimits bearbeiten","Edit spending and request limits"))
                            Button(t("Schleifentest","Loop test")) {
                                desk.change = Change(title:t("Test für \(name) mit 999 Werkzeugaufrufen simulieren? Kann eine echte, kostenpflichtige Anfrage auslösen.","Test \(name) with 999 estimated tool calls? May trigger a paid provider request."),
                                    path:"invoke",body:["provider":"opencode_zen","op":"chat","tool_calls_est":999,"tokens_est":10,
                                    "arguments":["message":"ui loop test"],"agent_id":name,"request_class":"interactive"],consumer:name)
                            }.help(t("Schleifenschutz testen. Nach Bestätigung sind Kosten möglich.","Test loop protection. Charges may apply after confirmation."))
                        }
                        values(agent,["protected","status","usd","remaining_usd"] + Protection.fields)
                        DisclosureGroup(t("Alle Details","All details")) { facts(agent) }.help(t("Einzelheiten ein- oder ausblenden","Show or hide details"))
                    }.surface()
                }
            }
        case .providers:
            let providers = control.rows("providers")
            if providers.isEmpty { empty }
            LazyVGrid(columns: cards, spacing: 12) {
                ForEach(providers.indices,id:\.self) { i in
                    VStack(alignment: .leading, spacing: 10) {
                        let row = providers[i]
                        Button(row.str("provider")) { rightFilm = false; desk.select(Selection(provider:row.str("provider"))) }.font(.headline).buttonStyle(.link).help(t("Anbieterdetails öffnen","Open provider details"))
                        values(row,["enabled","status","success_rate","latency_ms_avg","usd","circuit"])
                        DisclosureGroup("Details") { facts(row) }.help(t("Einzelheiten ein- oder ausblenden","Show or hide details"))
                    }.surface()
                }
            }
        case .proof:
            HStack {
                TextField(t("Anbieter","Provider"),text:$provider)
                Button(t("Ausfall testen","Test failure")) {
                    desk.change = Change(title:t("Acht Testanfragen für \(provider) starten? Providerkosten möglich.","Run eight test requests for \(provider)? Charges may apply."),
                                         path:"chaos/test",body:["provider":provider,"requests":8,"intent":"free_llm"])
                }.disabled(provider.isEmpty).help(t("Acht Testanfragen nach Bestätigung. Kosten möglich.","Send eight requests after confirmation. Charges may apply."))
            }
            Button(t("Zertifikat aktualisieren","Refresh certificate")) { desk.refresh() }.help(t("Aktuellen Prüfnachweis neu laden","Reload the latest test certificate"))
            Text(t("Prüfnachweis","Certificate")).font(.headline)
            facts(data.obj("certificate"))
            Text(t("Belastbarkeit","Resilience")).font(.headline)
            facts(control.obj("resilience"))
            Text(t("Ausfalltest","Failure test")).font(.headline)
            facts(control.obj("chaos"))
        case .audit:
            Toggle(t("Nur abgelehnte Anfragen","Denied only"),isOn:$desk.denied).onChange(of:desk.denied) { _ in desk.refresh() }.help(t("Protokoll auf Ablehnungen einschränken","Filter the log to rejected requests"))
            records(data.obj("audit").rows("events"))
        default: EmptyView()
        }
    }

    private var empty: some View {
        VStack(spacing:10) {
            Image(systemName:"tray").font(.title).foregroundStyle(brand)
            Text(desk.busy ? t("Wird geladen …","Loading …") : t("Keine Einträge","No entries")).foregroundStyle(.secondary)
        }.frame(maxWidth:.infinity).padding(.vertical,44)
    }
    @ViewBuilder private func records(_ rows:[Row], _ keys:[String] = []) -> some View {
        if rows.isEmpty { empty }
        LazyVGrid(columns: cards, spacing: 12) {
            ForEach(rows.indices,id:\.self) { index in
                let row = rows[index]
                let lead = keys.first ?? "event"
                if row[lead] is String {
                    VStack(alignment: .leading, spacing: 8) {
                        Text(row.str(lead)).font(.headline)
                        values(row, (keys.isEmpty ? row.keys.sorted() : keys).filter { $0 != lead })
                    }.surface()
                } else { facts(row,keys) }
            }
        }
    }
    private func display(_ row: Row, _ field: String) -> String {
        if !expert, field.hasSuffix("_at"), let stamp = row[field] as? String,
           let date = try? Date.ISO8601FormatStyle(includingFractionalSeconds: true).parse(stamp) {
            return date.formatted(date: .numeric, time: .shortened)
        }
        if field.hasSuffix("_microusd") { return row.money(field) }
        if field == "success_rate", let rate = row[field] as? Double {
            return rate.formatted(.percent.precision(.fractionLength(0...1)))
        }
        return row.str(field)
    }
    private func label(_ key:String) -> String {
        if expert { return key }
        let name = key.replacingOccurrences(of:"_microusd",with:"")
        if !desk.en, let de = Self.labels[name] { return de }
        return name.replacingOccurrences(of:"_",with:" ").capitalized
    }
    private static let labels = [
        "consumers_protected":"Geschützte Agenten","consumers_pressure":"Agenten am Limit","admit_denies":"Ablehnungen",
        "latency_ms_avg":"Mittlere Latenz (ms)","circuit":"Schutzschalter","scope_id":"Geltungsbereich","limit":"Limit",
        "loop_stops":"Schleifen gestoppt","failovers_seen":"Ausweichrouten","agent_protection_blocks":"Schutzstopps",
        "resilience_score":"Belastbarkeit","providers_degraded":"Eingeschränkte Anbieter","circuits_open":"Offene Schutzschalter",
        "provider":"Anbieter","model_id":"Modell","model":"Modell","events":"Ereignisse","period":"Zeitraum",
        "firm":"Belegt","estimated":"Geschätzt","unknown_events":"Unbekannt","unknown_floor":"Mindestens",
        "component":"Komponente","variant":"Variante","amount":"Betrag","currency":"Währung","unit":"Einheit",
        "checked_at":"Geprüft","scope":"Bereich","window":"Zeitraum","used_at_least":"Mindestens verbraucht",
        "state":"Zustand","mode":"Modus","tasks":"Aufgaben","succeeded":"Erfolgreich","success_rate":"Erfolgsquote",
        "cost_per_success":"Kosten je Erfolg","remaining":"Verbleibend","remaining_lower":"Mindestens verfügbar",
        "certain":"Gesichert","snapshot_quality":"Datenqualität","as_of":"Stand","metric":"Messgröße","used":"Verbraucht",
        "reset_rule":"Rücksetzung","access_kind":"Zugang","account_id":"Konto","present":"Vorhanden","enabled":"Aktiv",
        "protected":"Geschützt","remaining_usd":"Übrig (USD)","attention":"Hinweise","activity":"Aktivität",
        "recent_denies":"Letzte Ablehnungen","discovered_agents":"Erkannte Agenten","models":"Modelle","prices":"Preise",
        "last_ok_at":"Letzter Erfolg","last_try_at":"Letzter Versuch","age_s":"Alter (s)","stale_warning":"Veraltet",
        "last_error":"Letzter Fehler","consecutive_failures":"Fehler in Folge","synced":"Abgeglichen",
        "max_usd_day":"USD / Tag","max_usd_hour":"USD / Stunde","max_usd_request":"USD / Anfrage",
        "max_tool_calls":"Werkzeugaufrufe","max_requests_minute":"Anfragen / Minute","calls":"Aufrufe","errors":"Fehler",
        "frozen":"Gesperrt","requests_blocked":"Anfragen blockiert","agents_protected":"Agenten geschützt",
        "usd_spent_today":"Heute (USD)","score":"Bewertung","message":"Meldung","reason":"Grund","event":"Ereignis"
    ]
    private func facts(_ row:Row, _ keys:[String] = []) -> some View {
        Group { if !row.isEmpty { values(row,keys).surface() } }
    }
    private func values(_ row:Row, _ keys:[String]) -> some View {
        let fields = (keys.isEmpty ? row.keys.sorted() : keys).filter { row[$0] != nil }
        return Group {
            if !fields.isEmpty {
                VStack(alignment:.leading,spacing:6) {
                    ForEach(fields,id:\.self) { field in
                        if let child = row[field] as? Row {
                            DisclosureGroup(label(field)) { AnyView(facts(child)) }.help(t("Einzelheiten ein- oder ausblenden","Show or hide details"))
                        } else if let list = row[field] as? [Row] {
                            DisclosureGroup(label(field) + " · \(list.count)") { AnyView(records(list)) }.help(t("Einzelheiten ein- oder ausblenden","Show or hide details"))
                        } else {
                            LabeledContent(label(field)) {
                                Text(display(row,field))
                                    .monospacedDigit().multilineTextAlignment(.trailing).foregroundStyle(.primary)
                            }
                        }
                    }
                }.font(.system(size:12))
            }
        }
    }
}

private struct Protection: View {
    static let fields = ["max_usd_day","max_usd_hour","max_usd_request","max_tool_calls","max_requests_minute"]
    @ObservedObject var desk: Desk
    let row: Row
    @Environment(\.dismiss) var dismiss
    @State private var name = ""
    @State private var values = Array(repeating:"",count:5)
    @State private var confirm = false
    private var envelope: Row? {
        var limits: Row = [:]
        for (i,key) in Self.fields.enumerated() {
            let raw = values[i].replacingOccurrences(of:",",with:".")
            if raw.isEmpty && row.isEmpty { continue }
            guard let n = Double(raw.isEmpty ? "0" : raw), n.isFinite, n >= 0 else { return nil }
            if i >= 3 {
                guard let count = Int(exactly:n) else { return nil }
                limits[key] = count
            } else { limits[key] = n }
        }
        if row.isEmpty {
            guard desk.control.yes("ok"), limits.values.contains(where:{ ($0 as? NSNumber)?.doubleValue ?? 0 > 0 }),
                  !desk.control.rows("consumers").contains(where: { $0.str("consumer") == name }) else { return nil }
            limits["allowed_intents"] = ["free_llm","llm"]
            limits["allowed_ops"] = ["chat","status","search"]
        }
        return limits
    }
    var body: some View {
        VStack(alignment:.leading,spacing:14) {
            Text(desk.t("Agentenschutz","Agent protection")).font(.title2.bold())
            TextField("Agent",text:$name).disabled(!row.isEmpty)
            let labels = desk.en ? ["USD / day","USD / hour","USD / request","Tool calls","Requests / minute"] :
                ["USD / Tag","USD / Stunde","USD / Anfrage","Werkzeugaufrufe","Anfragen / Minute"]
            ForEach(Self.fields.indices,id:\.self) { i in
                LabeledContent(labels[i]) { TextField("0",text:$values[i]).frame(width:120) }
            }
            Text(row.isEmpty ? desk.t("Neuer Name und mindestens ein positives Limit. Freigaben für free_llm, llm · chat, status, search.","New name and at least one positive limit. Allows free_llm, llm · chat, status, search.") :
                    desk.t("Leere Felder werden als 0 gespeichert. Bestehende Limits können entfallen.","Blank fields save as 0 and may remove existing limits."))
                .foregroundStyle(.secondary)
            HStack {
                Button(desk.t("Abbrechen","Cancel")) { dismiss() }.help(desk.t("Ohne Speichern schließen","Close without saving"))
                Spacer()
                Button(desk.t("Speichern","Save")) { confirm = true }.help(desk.t("Limits vor dem Speichern bestätigen","Review limits before saving"))
                    .disabled(!Desk.validName(name) || envelope == nil)
            }
        }.frame(width:390).padding(24).background(FamilyPalette.surface)
        .onAppear {
            if !row.isEmpty {
                name = row.str("consumer")
                values = Self.fields.map { row.str($0) == "—" ? "" : row.str($0) }
            }
        }.alert(desk.t("Limits für \(name) speichern?","Save limits for \(name)?"),isPresented:$confirm) {
            Button("OK") {
                guard let envelope else { return }
                desk.submit(Change(title:name,path:"config",body:["consumer_envelopes":[name:envelope]], creating:row.isEmpty))
                dismiss()
            }.help(desk.t("Bestätigte Limits speichern","Save confirmed limits"))
            Button(desk.t("Abbrechen","Cancel"),role:.cancel) {}.help(desk.t("Ohne Speichern schließen","Close without saving"))
        }
    }
}
