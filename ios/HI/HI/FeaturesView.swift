import SwiftUI

// 1.3.0: Decline, HUMAN Money, Heartbeat and Wave read the pages the nightly update writes. Shield, Lens and Contagion
// left the app: their numbers were never measured, and the website withdrew them on 2026-12-09.

struct FeaturesView: View {
    var body: some View {
        NavigationStack {
            List {
                Section("ON THE RECORD") {
                    NavigationLink { DeclineView() } label: {
                        FeatureRow(icon: "exclamationmark.triangle.fill", title: "HUMAN Decline", desc: "Companies with a warning sign on record")
                    }
                    NavigationLink { PublicMoneyView() } label: {
                        FeatureRow(icon: "building.columns.fill", title: "HUMAN Money", desc: "Federal contracts, tax credits and support")
                    }
                    NavigationLink { HeartbeatView() } label: {
                        FeatureRow(icon: "heart.fill", title: "HUMAN Heartbeat", desc: "Late reports, corrections and score moves")
                    }
                    NavigationLink { WaveView() } label: {
                        FeatureRow(icon: "chart.bar.xaxis", title: "HUMAN Wave", desc: "Pay, injuries and sales, by industry")
                    }
                }
                Section("PHONE EXTENSION") {
                    NavigationLink { PhoneExtensionView() } label: {
                        FeatureRow(icon: "apps.iphone", title: "Phone Extension", desc: "Score any app when you open it")
                    }
                }
            }
            .listStyle(.insetGrouped).navigationTitle("Features").navigationBarTitleDisplayMode(.large)
        }
    }
}

struct FeatureRow: View {
    let icon: String; let title: String; let desc: String
    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: icon).font(.system(size: 20)).foregroundColor(.hiNavy).frame(width: 28)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.system(size: 15, weight: .semibold)).foregroundColor(.hiNavy)
                Text(desc).font(.system(size: 12)).foregroundColor(.secondary)
            }
        }.padding(.vertical, 4)
    }
}

// MARK: - Shared page parts

/// Loads one nightly page, then shows it, or says it is not available.
struct NightlyPage<Page, Content: View>: View {
    let title: String
    let intro: String
    let load: () async -> Page?
    @ViewBuilder let content: (Page) -> Content
    @State private var page: Page?
    @State private var isLoading = true

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 14) {
                Text(intro).font(.system(size: 13)).foregroundColor(.secondary).lineSpacing(2)
                    .fixedSize(horizontal: false, vertical: true)
                if let p = page {
                    content(p)
                } else if isLoading {
                    ProgressView().frame(maxWidth: .infinity).padding(.vertical, 60)
                } else {
                    Text("This list is written by the nightly update and is not available right now.")
                        .font(.system(size: 14)).foregroundColor(.secondary)
                        .frame(maxWidth: .infinity).multilineTextAlignment(.center).padding(.vertical, 60)
                }
                Disclaimer().padding(.top, 8)
            }.padding()
        }
        .background(Color.hiBackground)
        .navigationTitle(title).navigationBarTitleDisplayMode(.inline)
        .task {
            page = await load()
            isLoading = false
        }
    }
}

struct StatRow: View {
    let stats: [(value: String, label: String)]
    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            ForEach(Array(stats.enumerated()), id: \.offset) { _, s in
                VStack(spacing: 2) {
                    Text(s.value).font(HIFont.score(20)).foregroundColor(.hiNavy)
                    Text(s.label).font(.system(size: 11)).foregroundColor(.secondary).multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
            }
        }
        .padding(.vertical, 12).padding(.horizontal, 8)
        .background(Color.hiSystemBg).cornerRadius(12)
    }
}

/// The company in a shaded header, its facts underneath: the same card as the website.
struct FactCard: View {
    let item: FactCompany
    let note: String

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            NavigationLink {
                CompanyDetailView(company: Company(name: item.company, ticker: item.ticker, composite: item.composite))
            } label: {
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(NameNormalizer.display(item.company)).font(HIFont.title(18)).foregroundColor(.hiNavy)
                            .multilineTextAlignment(.leading)
                        Text([item.industry_group, note].compactMap { $0 }.joined(separator: " · "))
                            .font(.system(size: 11)).foregroundColor(.secondary).multilineTextAlignment(.leading)
                    }
                    Spacer()
                    ScoreCircle(score: item.composite.map { Int($0.rounded()) }, size: 40)
                    Image(systemName: "chevron.right").font(.caption).foregroundColor(.secondary)
                }
                .padding(14)
                .background(Color(red: 0.929, green: 0.949, blue: 0.969))
            }
            .buttonStyle(.plain)
            if let t = item.contract_text {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Federal contracts").font(.system(size: 13, weight: .bold)).foregroundColor(.hiNavy)
                    Text(t).font(.system(size: 13)).lineSpacing(2).fixedSize(horizontal: false, vertical: true)
                    SourceLink(source: "USAspending.gov", url: item.url)
                }.padding(14)
                Divider()
            }
            ForEach(Array(item.facts.enumerated()), id: \.offset) { i, f in
                if i > 0 { Divider() }
                FactText(name: f.name, score: f.score, color: f.score.map { Color.hiScore($0) } ?? .secondary,
                         text: f.text, source: f.source, url: f.url).padding(14)
            }
        }
        .background(Color.hiSystemBg)
        .cornerRadius(12)
        .shadow(color: .black.opacity(0.04), radius: 6, y: 2)
    }
}

// MARK: - Decline

struct DeclineView: View {
    @Environment(APIService.self) var api
    @State private var filter = "All"

    var body: some View {
        NightlyPage(
            title: "HUMAN Decline",
            intro: "A warning sign is a measured signal scoring 35 or lower, or a late or corrected SEC report in the last three years. This shows where companies stand today, not whether they are getting worse.",
            load: { await api.decline() }
        ) { page in
            StatRow(stats: [
                ("\(page.with_signs ?? page.companies.count)", "with a warning sign"),
                ("\(page.companies.filter { ($0.signs ?? 0) >= 2 }.count)", "with 2 or more"),
                ("\(page.graded ?? 0)", "companies checked"),
            ])
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(filters(page), id: \.self) { f in
                        Button { filter = f } label: {
                            Text(f).font(.system(size: 12, weight: .semibold))
                                .padding(.horizontal, 14).padding(.vertical, 8)
                                .background(filter == f ? Color.hiNavy : Color.hiGray6)
                                .foregroundColor(filter == f ? .white : .primary).cornerRadius(16)
                        }
                    }
                }
            }
            ForEach(shown(page)) { c in
                FactCard(item: c, note: "\(c.facts.count) warning sign\(c.facts.count == 1 ? "" : "s")")
            }
        }
    }

    private func filters(_ page: DeclinePage) -> [String] {
        var count: [String: Int] = [:]
        for c in page.companies { for f in c.facts { count[f.name, default: 0] += 1 } }
        return ["All", "2 or more"] + count.keys.sorted { (count[$0] ?? 0, $1) > (count[$1] ?? 0, $0) }
    }

    private func shown(_ page: DeclinePage) -> [FactCompany] {
        switch filter {
        case "All": return page.companies
        case "2 or more": return page.companies.filter { $0.facts.count >= 2 }
        default: return page.companies.filter { c in c.facts.contains { $0.name == filter } }
        }
    }
}

// MARK: - HUMAN Money

struct PublicMoneyView: View {
    @Environment(APIService.self) var api
    @State private var list = 0

    var body: some View {
        NightlyPage(
            title: "HUMAN Money",
            intro: "What big companies get from the public, next to how they treat it. Nothing here is scored. State and city tax breaks and loans are not included yet, so a company not listed may still get public money.",
            load: { await api.contracts() }
        ) { page in
            Picker("List", selection: $list) {
                Text("Federal contracts").tag(0)
                Text("Tax credits and support").tag(1)
            }
            .pickerStyle(.segmented)
            if list == 0 {
                explain("Awarded $100 million or more in the last 12 months, and under 47.5 on injuries, worker pay, greenhouse gases, toxic releases or taxes paid. Contracts are payment for goods and services, not aid.")
                StatRow(stats: [
                    ("\(page.companies.count)", "with a low mark"),
                    ("\(page.checked ?? 0)", "big contractors checked"),
                    (money(page.checked_total ?? 0), "their contracts, 12 months"),
                ])
                ForEach(page.companies) { c in
                    FactCard(item: c, note: money(c.contracts ?? 0) + " in federal contracts")
                }
            } else {
                explain("Companies whose own annual report shows $100 million or more a year, next to the income tax they paid.")
                if let credits = page.credits, !credits.isEmpty {
                    ForEach(credits) { c in
                        FactCard(item: c, note: money(c.amount ?? 0) + " in a year")
                    }
                } else {
                    explain("This list is written by the nightly update and is not available right now.")
                }
            }
        }
    }

    private func explain(_ text: String) -> some View {
        Text(text).font(.system(size: 13)).foregroundColor(.secondary).lineSpacing(2)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func money(_ v: Double) -> String {
        v >= 1e9 ? String(format: "$%.1fB", v / 1e9) : "$\(Int((v / 1e6).rounded()))M"
    }
}

// MARK: - Heartbeat

struct HeartbeatView: View {
    @Environment(APIService.self) var api

    var body: some View {
        NightlyPage(
            title: "HUMAN Heartbeat",
            intro: "What happened, newest first: late SEC reports and corrected financial statements from the last year, and every score that moved by 3 points or more overnight.",
            load: { await api.heartbeat() }
        ) { page in
            if page.events.isEmpty {
                Text("Nothing to report.").font(.system(size: 14)).foregroundColor(.secondary)
            }
            ForEach(page.events) { e in
                VStack(alignment: .leading, spacing: 5) {
                    HStack {
                        Text(day(e.date)).font(.system(size: 11)).foregroundColor(.secondary)
                        Spacer()
                        Text(e.kind.capitalized).font(.system(size: 11, weight: .bold)).foregroundColor(.hiOrange)
                    }
                    NavigationLink {
                        CompanyDetailView(company: Company(name: e.company, ticker: e.ticker, composite: e.composite))
                    } label: {
                        HStack {
                            Text(NameNormalizer.display(e.company)).font(HIFont.title(17)).foregroundColor(.hiNavy).multilineTextAlignment(.leading)
                            Spacer()
                            Image(systemName: "chevron.right").font(.caption).foregroundColor(.secondary)
                        }
                    }
                    .buttonStyle(.plain)
                    Text(e.text).font(.system(size: 13)).lineSpacing(2).fixedSize(horizontal: false, vertical: true)
                    SourceLink(source: e.source, url: e.url)
                }
                .padding(14)
                .background(Color.hiSystemBg).cornerRadius(12)
            }
        }
    }

    /// "2026-11-09" to "Nov 9, 2026"
    private func day(_ iso: String) -> String {
        let p = iso.split(separator: "-").compactMap { Int($0) }
        let m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        guard p.count == 3, (1...12).contains(p[1]) else { return iso }
        return "\(m[p[1] - 1]) \(p[2]), \(p[0])"
    }
}

// MARK: - Wave

struct WaveView: View {
    @Environment(APIService.self) var api

    var body: some View {
        NightlyPage(
            title: "HUMAN Wave",
            intro: "The typical company in each industry, lowest worker pay first. Each figure is the middle one among the graded companies that report it.",
            load: { await api.wave() }
        ) { page in
            ForEach(page.industries) { g in
                VStack(alignment: .leading, spacing: 8) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(g.industry_group).font(HIFont.title(17)).foregroundColor(.hiNavy)
                        Spacer()
                        Text("\(g.graded ?? 0) companies").font(.system(size: 11)).foregroundColor(.secondary)
                    }
                    line("Median worker's pay", g.worker_pay.map(dollars))
                    line("CEO pay against that worker's", g.ceo_pay_ratio.map { "\(whole($0)) times" })
                    line("Sales per worker", g.sales_per_worker.map(dollars))
                    line("Injuries against the expected rate", g.injury_ratio.map(injuries))
                    line("Filed late or corrected reports", g.late_or_restated.map { "\($0) of \(g.graded ?? 0)" })
                    line("Typical HI Grade", g.median_score.map { $0 == $0.rounded() ? "\(Int($0))" : String(format: "%.1f", $0) })
                }
                .padding(14)
                .background(Color.hiSystemBg).cornerRadius(12)
            }
        }
    }

    private func line(_ label: String, _ value: String?) -> some View {
        HStack {
            Text(label).font(.system(size: 13)).foregroundColor(.secondary)
            Spacer()
            Text(value ?? "Too few to say").font(.system(size: 13, weight: value == nil ? .regular : .semibold))
                .foregroundColor(value == nil ? .secondary : .hiNavy)
        }
    }

    private func whole(_ v: Double) -> String { Int(v.rounded()).formatted(.number.locale(Locale(identifier: "en_US"))) }
    private func dollars(_ v: Double) -> String { "$" + whole(v) }
    private func injuries(_ v: Double) -> String {
        let p = Int(((v - 1) * 100).rounded())
        return p == 0 ? "As expected" : "\(abs(p))% \(p > 0 ? "above" : "below")"
    }
}
