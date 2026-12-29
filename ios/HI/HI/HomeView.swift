import SwiftUI

struct HomeView: View {
    @Environment(APIService.self) var api
    @State private var searchText = ""
    @State private var results: [Company] = []
    @State private var topCompanies: [Company] = []
    @FocusState private var isSearchFocused: Bool
    
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 0) {
                    VStack(spacing: 8) {
                        Image("hi-logo")
                            .resizable()
                            .scaledToFit()
                            .frame(height: 120)
                        
                        Text("See how a company treats people.")
                            .font(.system(size: 22, weight: .regular, design: .serif))
                            .foregroundColor(.hiNavy)
                            .multilineTextAlignment(.center)
                            .accessibilityAddTraits(.isHeader)
                        Text("The first check before every decision.")
                            .font(.system(size: 14, weight: .regular))
                            .foregroundColor(.secondary)
                            .multilineTextAlignment(.center)
                            .padding(.top, 2)
                        
                        if let stats = api.stats {
                            Text("\(stats.graded_companies ?? 0) companies graded from public records")
                                .font(HIFont.caption()).foregroundColor(.secondary).padding(.top, 2)
                        }
                    }.padding(.top, 20).padding(.bottom, 16)
                    
                    searchBar
                    
                    if !results.isEmpty {
                        searchResults
                    }
                    
                    if results.isEmpty && !topCompanies.isEmpty {
                        VStack(alignment: .leading, spacing: 0) {
                            Text("TOP HI GRADES")
                                .font(.system(size: 11, weight: .bold))
                                .tracking(1.5)
                                .foregroundColor(.hiNavy)
                                .padding(.horizontal)
                                .padding(.top, 20)
                                .padding(.bottom, 12)
                            
                            LazyVStack(spacing: 0) {
                                ForEach(Array(topCompanies.enumerated()), id: \.element.id) { idx, company in
                                    NavigationLink(value: company) {
                                        CompanyRow(rank: idx + 1, company: company)
                                    }
                                    if idx < topCompanies.count - 1 {
                                        Divider().padding(.leading, 60)
                                    }
                                }
                            }
                            .background(Color.hiSystemBg)
                            .cornerRadius(12)
                            .shadow(color: .black.opacity(0.04), radius: 6, y: 2)
                            .padding(.horizontal)
                        }
                    }
                    
                    Disclaimer().padding(.horizontal, 24).padding(.top, 20)
                    Spacer(minLength: 40)
                }
            }
            .scrollDismissesKeyboard(.immediately)
            .background(Color.hiBackground)
            .navigationDestination(for: Company.self) { CompanyDetailView(company: $0) }
        }
        .task {
            let top = await api.top(limit: 100)
            var seen = Set<String>()
            var tops: [Company] = []
            
            for c in top {
                guard c.shownScore != nil else { continue }
                let key = c.id
                guard !seen.contains(key) else { continue }
                seen.insert(key)
                tops.append(c)
            }
            topCompanies = Array(tops.prefix(10))
        }
    }
    
    private var searchBar: some View {
        HStack {
            Image(systemName: "magnifyingglass").foregroundColor(.secondary)
            TextField("Search any company...", text: $searchText)
                .textFieldStyle(.plain).autocorrectionDisabled()
                .focused($isSearchFocused)
                .onSubmit {
                    isSearchFocused = false
                    Task { await doSearch() }
                }
            if !searchText.isEmpty {
                Button { searchText = ""; results = []; isSearchFocused = false } label: {
                    Image(systemName: "xmark.circle.fill").foregroundColor(.secondary)
                }
            }
        }
        .padding(12).background(Color.hiSystemBg).cornerRadius(12)
        .shadow(color: .black.opacity(0.06), radius: 8, y: 2).padding(.horizontal)
        .onChange(of: searchText) { _, _ in
            Task { try? await Task.sleep(nanoseconds: 300_000_000); await doSearch() }
        }
    }
    
    private var searchResults: some View {
        LazyVStack(spacing: 0) {
            ForEach(results) { company in
                NavigationLink(value: company) {
                    CompanyRow(company: company)
                }
                .simultaneousGesture(TapGesture().onEnded {
                    isSearchFocused = false
                })
                Divider().padding(.leading, 60)
            }
        }
        .background(Color.hiSystemBg).cornerRadius(12)
        .shadow(color: .black.opacity(0.04), radius: 6, y: 2)
        .padding(.horizontal).padding(.top, 8)
    }
    
    private func doSearch() async {
        guard !searchText.isEmpty else { results = []; return }
        let asked = searchText
        let found = await api.search(asked)
        if asked == searchText { results = found }      // a slow answer to an earlier word must not replace this one
    }
}

/// The one way the app shows a score. A dash means there is no score.
struct ScoreCircle: View {
    let score: Int?
    var isGold = false
    var size: CGFloat = 44

    var body: some View {
        ZStack {
            Circle().fill(color).frame(width: size, height: size)
            Text(score.map(String.init) ?? "–")
                .font(.system(size: size * 0.37, weight: .heavy, design: .rounded))
                .foregroundColor(.white)
        }
        .accessibilityLabel(Text(score == nil ? "No score yet" : "HI Grade \(score ?? 0)"))
    }

    private var color: Color {
        guard let s = score else { return Color(red: 0.61, green: 0.64, blue: 0.69) }
        return isGold ? .hiGold : .hiScore(Double(s))
    }
}

struct CompanyRow: View {
    var rank: Int? = nil
    let company: Company

    var body: some View {
        HStack(spacing: 12) {
            if let rank {
                Text("#\(rank)")
                    .font(.system(size: 13, weight: .bold, design: .rounded))
                    .foregroundColor(.secondary)
                    .frame(width: 30, alignment: .leading)
            }
            ScoreCircle(score: company.shownScore, isGold: company.hi_balanced == true, size: 42)
            VStack(alignment: .leading, spacing: 2) {
                Text(company.name)
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(.hiNavy)
                    .lineLimit(1)
                Text(detail)
                    .font(HIFont.caption(11))
                    .foregroundColor(.secondary)
                    .lineLimit(1)
            }
            Spacer()
            Image(systemName: "chevron.right").font(.caption).foregroundColor(.secondary)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
    }

    private var detail: String {
        if company.shownScore == nil { return company.statusText }
        let ticker = (company.ticker ?? "").isEmpty ? nil : company.ticker
        return [ticker, company.industry_group].compactMap { $0 }.joined(separator: " · ")
    }
}
