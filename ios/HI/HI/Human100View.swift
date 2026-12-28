import SwiftUI

struct Human100View: View {
    @Environment(APIService.self) var api
    @State private var entries: [Human100Entry] = []
    @State private var isLoading = true
    
    var body: some View {
        NavigationStack {
            Group {
                if isLoading {
                    ProgressView("Loading HUMAN 100...").frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if entries.isEmpty {
                    Text("No data available.").foregroundColor(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    List {
                        ForEach(Array(entries.enumerated()), id: \.offset) { idx, entry in
                            NavigationLink(value: companyFrom(entry)) {
                                h100Row(rank: idx + 1, entry: entry)
                            }
                        }
                        Disclaimer().padding(.vertical, 8).listRowSeparator(.hidden)
                    }.listStyle(.plain)
                }
            }
            .navigationTitle("HUMAN 100™").navigationBarTitleDisplayMode(.large)
            .navigationDestination(for: Company.self) { CompanyDetailView(company: $0) }
        }
        .task {
            let raw = await api.human100()
            // One row per ticker, highest score first
            var seen = Set<String>()
            let deduped = raw.filter { e in
                guard let ticker = e.ticker, !ticker.isEmpty else { return false }
                guard !seen.contains(ticker) else { return false }
                seen.insert(ticker)
                return true
            }
            entries = deduped.sorted { ($0.composite ?? 0) > ($1.composite ?? 0) }
            isLoading = false
        }
    }
    
    private func h100Row(rank: Int, entry: Human100Entry) -> some View {
        HStack(spacing: 12) {
            Text("#\(rank)")
                .font(.system(size: 13, weight: .bold, design: .rounded))
                .foregroundColor(.secondary)
                .frame(width: 36, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Text(NameNormalizer.display(entry.company ?? ""))
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundColor(.hiNavy)
                    .lineLimit(1)
                Text([entry.ticker, entry.industry_group].compactMap { $0 }.joined(separator: " · "))
                    .font(.system(size: 11))
                    .foregroundColor(.secondary)
                    .lineLimit(1)
            }
            Spacer()
            ScoreCircle(score: entry.composite.map { Int($0.rounded()) }, isGold: entry.hi_balanced == true, size: 38)
        }
    }

    private func companyFrom(_ entry: Human100Entry) -> Company {
        Company(name: entry.company, ticker: entry.ticker, composite: entry.composite, isGold: entry.hi_balanced == true)
    }
}
