import SwiftUI

struct CompanyDetailView: View {
    @Environment(APIService.self) var api
    @Environment(FavoritesManager.self) var favorites
    let company: Company
    @State private var fullData: Company?
    @State private var isLoading = true
    @State private var expandedDims: Set<String> = []

    private var c: Company { fullData ?? company }

    private static let dimensions: [(letter: String, name: String, icon: String)] = [
        ("H", "Human Consciousness", "brain.head.profile"),
        ("U", "Understanding & Empathy", "heart.fill"),
        ("M", "Moral & Ethical Conduct", "scale.3d"),
        ("A", "Alive & Environmental", "leaf.fill"),
        ("N", "Natural Transparency", "eye.fill"),
    ]

    // The 16 signals we look for (spec v1.17.0), named as on the website's company page.
    static let signalNames: [String: String] = [
        "H.1": "Workers for its sales",
        "U.1": "Complaint relief", "U.2": "Worker injuries", "U.6": "Worker pay",
        "M.1": "Complaint volume", "M.2": "Data breaches", "M.3": "Taxes paid", "M.4": "Product recalls", "M.5": "Political spending",
        "A.1": "Greenhouse gases", "A.2": "Water", "A.3": "Toxic releases", "A.4": "Product lifecycle",
        "N.2": "Reporting quality", "N.3": "Worker facts shared", "N.5": "SEC filing record",
    ]

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                headerSection
                if fullData == nil && isLoading {
                    ProgressView().padding(.vertical, 40)
                } else if fullData == nil {
                    messageCard("Could not load the details", "Check your connection and try again.")
                } else {
                    if c.shownScore == nil { noScoreCard }
                    // The website's order: how it compares, HUMAN dimensions, why this score, sources
                    if c.shownScore != nil {
                        compareSection
                        dimensionsSection
                    }
                    if let r = c.reasons, !r.isEmpty { reasonsSection(r) }
                    footerSection
                }
                Spacer(minLength: 40)
            }.padding()
        }
        .background(Color.hiBackground)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button { favorites.toggle(c) } label: {
                    Image(systemName: favorites.isFavorite(c) ? "star.fill" : "star")
                        .foregroundColor(favorites.isFavorite(c) ? .hiGold : .secondary)
                }
                .accessibilityLabel(favorites.isFavorite(c) ? "Remove from watchlist" : "Add to watchlist")
            }
        }
        .task {
            // Search results already carry the full record; the lists do not.
            if company.reasons != nil || company.graded == false { fullData = company }
            else { fullData = await api.full(company) }
            isLoading = false
            if fullData != nil {
                favorites.addRecent(c)
                favorites.refresh(c)
            }
        }
    }

    private func card<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        content()
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.hiSystemBg)
            .cornerRadius(16)
            .shadow(color: .black.opacity(0.04), radius: 8, y: 2)
    }

    private func heading(_ text: String) -> some View {
        Text(text).font(.system(size: 13, weight: .bold)).tracking(0.5).foregroundColor(.hiNavy)
    }

    // MARK: - Header

    private var headerSection: some View {
        VStack(spacing: 8) {
            ScoreCircle(score: c.shownScore, isGold: c.hi_balanced == true, size: 84)
            Text(c.name)
                .font(HIFont.title(22))
                .foregroundColor(.hiNavy)
                .multilineTextAlignment(.center)
            HStack(spacing: 6) {
                if let ticker = c.ticker, !ticker.isEmpty {
                    Text(ticker)
                        .font(.system(size: 11, weight: .bold, design: .monospaced))
                        .foregroundColor(.secondary)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Color.hiGray6).cornerRadius(4)
                }
                if let group = c.industry_group {
                    Text(group).font(.system(size: 12)).foregroundColor(.secondary)
                }
            }
            if c.shownScore != nil {
                if let cov = c.coverage_label {
                    Text("HI Grade, " + cov).font(.system(size: 12)).foregroundColor(.secondary)
                }
            } else {
                Text(c.statusText).font(.system(size: 14, weight: .semibold)).foregroundColor(.secondary)
            }
        }
        .frame(maxWidth: .infinity)
        .padding()
        .background(Color.hiSystemBg)
        .cornerRadius(16)
        .shadow(color: .black.opacity(0.04), radius: 8, y: 2)
    }

    private var noScoreCard: some View {
        c.grade_status == "not_enough_data"
            ? messageCard("Not enough data yet", "A grade needs at least two measured signals. We have fewer than that for this company, so there is no number.")
            : messageCard("Not yet graded", "None of the public records we score covers this company yet, so there is no number. Most scores start from SEC filings, which private companies do not have to publish.")
    }

    private func messageCard(_ title: String, _ text: String) -> some View {
        card {
            VStack(alignment: .leading, spacing: 6) {
                heading(title)
                Text(text).font(.system(size: 13)).foregroundColor(.secondary).fixedSize(horizontal: false, vertical: true)
            }.padding()
        }
    }

    // MARK: - Why this score

    private func reasonsSection(_ reasons: [Reason]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            heading(c.shownScore == nil ? "What we know" : "Why this score").padding(.leading, 4)
            card {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(reasons.enumerated()), id: \.offset) { i, r in
                        if i > 0 { Divider() }
                        if r.group != (i > 0 ? reasons[i - 1].group : nil) {
                            Text(r.group ?? "Signals and records")
                                .font(.system(size: 14, weight: .bold)).foregroundColor(.hiNavy)
                                .padding(.horizontal, 14).padding(.top, 12).padding(.bottom, 2)
                                .accessibilityAddTraits(.isHeader)
                        }
                        ReasonRow(reason: r)
                    }
                    if c.shownScore != nil, let math = c.score_math {
                        Divider()
                        VStack(alignment: .leading, spacing: 4) {
                            Text("The math: ").font(.system(size: 12, weight: .bold)) + Text(math).font(.system(size: 12))
                            Text("Each letter is the average of its signals. The 50 keeps a score that rests on little data near the middle.")
                                .font(.system(size: 11)).foregroundColor(.secondary)
                        }
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(14)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.hiGray6.opacity(0.6))
                    }
                }
            }
        }
    }

    // MARK: - How it compares

    @ViewBuilder
    private var compareSection: some View {
        if let all = c.graded_median {
            HStack(spacing: 12) {
                if let peer = c.peer_median, let n = c.peer_n {
                    compareBox("Its industry", peer, "\(n) graded companies")
                }
                compareBox("All companies", all, "\(c.graded_n ?? 0) graded companies")
            }
        }
    }

    private func compareBox(_ title: String, _ median: Double, _ note: String) -> some View {
        card {
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.system(size: 11, weight: .semibold)).foregroundColor(.secondary)
                Text("Typical score: " + (median == median.rounded() ? String(Int(median)) : String(format: "%.1f", median)))
                    .font(.system(size: 14, weight: .bold)).foregroundColor(.hiNavy)
                Text(note).font(.system(size: 11)).foregroundColor(.secondary)
            }.padding(12)
        }
    }

    // MARK: - Dimensions

    private var dimensionsSection: some View {
        card {
            VStack(alignment: .leading, spacing: 0) {
                heading("HUMAN Dimensions").padding(.bottom, 8)
                ForEach(Self.dimensions, id: \.letter) { d in
                    let open = expandedDims.contains(d.letter)
                    Button {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            if open { expandedDims.remove(d.letter) } else { expandedDims.insert(d.letter) }
                        }
                    } label: {
                        dimensionRow(d.letter, d.name, d.icon, open: open)
                    }
                    .buttonStyle(.plain)
                    if open { signalList(d.letter) }
                    if d.letter != "N" { Divider() }
                }
            }.padding()
        }
    }

    private func dimensionRow(_ letter: String, _ name: String, _ icon: String, open: Bool) -> some View {
        let value = c.dimension(letter)
        return HStack(spacing: 10) {
            Image(systemName: icon).font(.system(size: 16)).foregroundColor(.hiGold).frame(width: 28)
            VStack(alignment: .leading, spacing: 5) {
                HStack {
                    Text(letter).font(.system(size: 13, weight: .bold)).foregroundColor(.hiNavy)
                    Text(name).font(.system(size: 13)).foregroundColor(.secondary).lineLimit(1)
                    Spacer()
                    if let v = value {
                        Text("\(Int(v.rounded()))").font(.system(size: 15, weight: .heavy, design: .rounded)).foregroundColor(.hiScore(v))
                    } else {
                        Text("Not measured").font(.system(size: 12)).foregroundColor(.secondary)
                    }
                    Image(systemName: open ? "chevron.up" : "chevron.down").font(.system(size: 10)).foregroundColor(.secondary)
                }
                if let v = value { ScoreBar(value: v, height: 6) }
            }
        }
        .padding(.vertical, 10)
        .contentShape(Rectangle())
    }

    private func signalList(_ letter: String) -> some View {
        let measured = (c.measured_subsignals ?? []).filter { $0.hasPrefix(letter + ".") }.sorted()
        let missing = Self.signalNames.keys.filter { $0.hasPrefix(letter + ".") && !measured.contains($0) }.sorted()
        return VStack(alignment: .leading, spacing: 8) {
            ForEach(measured, id: \.self) { key in
                if let v = c.genome?[letter]?.scores?[key] {
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(Self.signalNames[key] ?? key).font(.system(size: 12))
                            Spacer()
                            Text(String(format: "%.1f", v)).font(.system(size: 12, weight: .bold, design: .rounded)).foregroundColor(.hiScore(v))
                        }
                        ScoreBar(value: v, height: 4)
                    }
                }
            }
            if !missing.isEmpty {
                Text("Not measured for this company: " + missing.map { (Self.signalNames[$0] ?? $0).lowercased() }.joined(separator: ", ") + ".")
                    .font(.system(size: 11)).foregroundColor(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.leading, 38)
        .padding(.bottom, 12)
    }

    // MARK: - Footer

    private var footerSection: some View {
        VStack(spacing: 4) {
            if let s = c.data_sources, !s.isEmpty {
                Text("Sources: " + s.joined(separator: ", "))
            }
            Disclaimer(company: c.name)
        }
        .font(.system(size: 11))
        .foregroundColor(.secondary)
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(.top, 4)
    }
}

// MARK: - Shared pieces

/// The same words as the website and the browser extension.
struct Disclaimer: View {
    var company: String? = nil

    var body: some View {
        VStack(spacing: 4) {
            Text("HI Grades are our opinion, based on public records and an open-source method. Records can be late, incomplete or wrong. Found a mistake? Email [hi@thehibalance.org](mailto:hi@thehibalance.org). Not financial, legal or investment advice.")
            if let company {
                Text("Not affiliated with or endorsed by \(company).")
            }
        }
        .font(.system(size: 11))
        .foregroundColor(.secondary)
        .multilineTextAlignment(.center)
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity)
    }
}

struct ScoreBar: View {
    let value: Double
    let height: CGFloat

    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.hiGray6)
                Capsule().fill(Color.hiScore(value)).frame(width: geo.size.width * CGFloat(min(max(value, 0), 100) / 100))
            }
        }.frame(height: height)
    }
}

/// One fact, its score and a link to the public record it came from.
struct ReasonRow: View {
    let reason: Reason

    private var mark: (icon: String, color: Color) {
        switch reason.effect {
        case "raises": return ("arrowtriangle.up.fill", .hiGreen)
        case "lowers": return ("arrowtriangle.down.fill", .hiRed)
        case "not scored": return ("circle", .secondary)
        default: return ("circle.fill", .secondary)
        }
    }

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: mark.icon).font(.system(size: 9)).foregroundColor(mark.color).frame(width: 12).padding(.top, 5)
            FactText(name: reason.name, score: reason.score, color: mark.color, text: reason.text, source: reason.source, url: reason.url)
        }
        .padding(14)
    }
}

struct FactText: View {
    let name: String
    let score: Double?
    var color: Color = .hiRed
    let text: String
    let source: String?
    let url: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                Text(name).font(.system(size: 13, weight: .bold)).foregroundColor(.hiNavy)
                Spacer()
                Text(score.map { String(format: "%.1f", $0) } ?? "Not scored")
                    .font(.system(size: 12, weight: .bold)).foregroundColor(color)
            }
            Text(text).font(.system(size: 13)).lineSpacing(2).fixedSize(horizontal: false, vertical: true)
            SourceLink(source: source, url: url)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct SourceLink: View {
    let source: String?
    let url: String?

    var body: some View {
        if let u = url, u.hasPrefix("https://"), let link = URL(string: u) {
            Link(destination: link) {
                HStack(spacing: 3) {
                    Text(source ?? "Source")
                    Image(systemName: "arrow.up.right")
                }
                .font(.system(size: 11, weight: .medium))
                .foregroundColor(.hiSky)
            }
        } else if let s = source {
            Text(s).font(.system(size: 11)).foregroundColor(.secondary)
        }
    }
}
