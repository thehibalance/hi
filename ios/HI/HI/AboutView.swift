import SwiftUI

struct AboutView: View {
    @Environment(APIService.self) var api
    
    private var frameworkRows: [(icon: String, title: String, subtitle: String)] {
        [
            ("brain.head.profile", "H — Human Consciousness",   "How many people it employs for its sales"),
            ("heart.fill",         "U — Understanding & Empathy", "Worker pay, injuries and complaint relief"),
            ("scale.3d",           "M — Moral & Ethical Conduct", "Taxes paid, complaints and data breaches"),
            ("leaf.fill",          "A — Alive & Environmental",  "Greenhouse gases and toxic releases"),
            ("eye.fill",           "N — Natural Transparency",   "Worker facts it shares and its SEC filing record"),
        ]
    }
    
    private var beforeYouRows: [(icon: String, title: String, desc: String)] {
        [
            ("cart.fill",           "Before you buy",      "Search a brand. See how the company treats the people behind the product."),
            ("briefcase.fill",      "Before you work",     "Look up the company before the interview. See worker pay, injuries and what the company says about its people."),
            ("chart.line.uptrend.xyaxis", "Before you invest", "Know what you're funding. Look up the companies in your fund and see how they treat people."),
            ("person.2.fill",       "Before you recommend", "Don't vouch for a brand you haven't checked. Ask Human kind? before your reputation is on it."),
        ]
    }
    
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 24) {
                    
                    // Hero
                    VStack(spacing: 8) {
                        Image("hi-logo")
                            .resizable()
                            .scaledToFit()
                            .frame(height: 80)
                        Text("Human kind?")
                            .font(.system(size: 16, weight: .medium))
                            .foregroundColor(.hiGold)
                    }.padding(.top, 20)
                    
                    // SECTION 1 — The First Check (NEW)
                    VStack(alignment: .leading, spacing: 10) {
                        HStack(spacing: 6) {
                            Text("💡").font(.system(size: 18))
                            Text("The First Check")
                                .font(.system(size: 17, weight: .bold, design: .serif))
                                .foregroundColor(.hiNavy)
                        }
                        Text("For centuries, we've made decisions through four filters: cost, time, convenience, risk. HI Grade asks what should come first — human intelligence: how a company treats people.")
                            .font(.system(size: 14))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                        Text("Human kind? Now you can find out.")
                            .font(.system(size: 14, weight: .semibold, design: .serif))
                            .italic()
                            .foregroundColor(.hiNavy)
                            .padding(.top, 4)
                    }.padding().frame(maxWidth: .infinity, alignment: .leading)
                     .background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 3 — The HUMAN Framework
                    VStack(alignment: .leading, spacing: 14) {
                        Text("The HUMAN Framework")
                            .font(.system(size: 15, weight: .bold))
                            .foregroundColor(.hiNavy)
                        Text("Five dimensions — the things AI can't be: conscious, empathetic, ethical, alive, and transparent.")
                            .font(.system(size: 12))
                            .foregroundColor(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.bottom, 4)
                        ForEach(frameworkRows, id: \.title) { row in
                            HStack(alignment: .top, spacing: 10) {
                                Image(systemName: row.icon)
                                    .font(.system(size: 16))
                                    .foregroundColor(.hiGold)
                                    .frame(width: 24)
                                    .padding(.top, 2)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(row.title)
                                        .font(.system(size: 13, weight: .semibold))
                                        .foregroundColor(.hiNavy)
                                    Text(row.subtitle)
                                        .font(.system(size: 11))
                                        .foregroundColor(.secondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            }
                        }
                    }.padding().background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 4 — Stats (UPDATED numbers)
                    if let stats = api.stats {
                        HStack(spacing: 0) {
                            statBox("\(stats.graded_companies ?? 0)", "Graded")
                            statBox("\(stats.data_sources ?? 0)", "Sources")
                            statBox("5", "Dimensions")
                            statBox("16", "Signals")
                        }.background(Color.hiSystemBg).cornerRadius(16)
                    }
                    
                    // SECTION 5 — What HI Grade does for you (NEW)
                    VStack(alignment: .leading, spacing: 16) {
                        Text("What HI Grade does for you")
                            .font(.system(size: 15, weight: .bold))
                            .foregroundColor(.hiNavy)
                        ForEach(beforeYouRows, id: \.title) { row in
                            HStack(alignment: .top, spacing: 12) {
                                Image(systemName: row.icon)
                                    .font(.system(size: 16))
                                    .foregroundColor(.hiGold)
                                    .frame(width: 24)
                                    .padding(.top, 2)
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(row.title)
                                        .font(.system(size: 13, weight: .semibold))
                                        .foregroundColor(.hiNavy)
                                    Text(row.desc)
                                        .font(.system(size: 11))
                                        .foregroundColor(.secondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            }
                        }
                    }.padding().background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 6 — How Scoring Works
                    VStack(alignment: .leading, spacing: 8) {
                        Text("How Scoring Works")
                            .font(.system(size: 15, weight: .bold))
                            .foregroundColor(.hiNavy)
                        Text("We look for 16 signals in public records: worker pay, injuries, taxes paid, pollution, data breaches, late SEC reports and more. Each measured signal scores 0 to 100, and each HUMAN dimension is the average of its measured signals. The score averages the measured dimensions and one neutral 50, so a company with little data stays near the middle.")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                        Text("Every score shows its facts, its sources and the math. A company with fewer than two measured signals gets no number. No AI in the scoring. No surveys. No pay-to-play.")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                        Text("Floor rule: if any measured dimension scores below 42, the score is capped at 50. One failing dimension can't be averaged away.")
                            .font(.system(size: 12))
                            .foregroundColor(.secondary)
                            .padding(.top, 4)
                    }.padding().background(Color.hiSystemBg).cornerRadius(16)
                    
                    // What makes it different
                    VStack(alignment: .leading, spacing: 10) {
                        Text("What makes it different")
                            .font(.system(size: 17, weight: .bold, design: .serif))
                            .foregroundColor(.hiNavy)
                        Text("Most company ratings are built for investors. This one is built for people. Every score shows its facts, its sources and its math. If we can't measure something, we say so. **No company can pay for a score or to change one.**")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                    }.padding().frame(maxWidth: .infinity, alignment: .leading)
                     .background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 7 — The Founder (NEW)
                    VStack(alignment: .leading, spacing: 10) {
                        Text("The Founder")
                            .font(.system(size: 17, weight: .bold, design: .serif))
                            .foregroundColor(.hiNavy)
                        Text("HI Grade started on Earth Day 2025 with a simple question: **if AI is changing everything, who's measuring what we're losing?**")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                        Text("I'd spent years in technology — enough to know what AI could do, and enough to worry about what it was replacing. Not just jobs. **The craft behind the work. The empathy in the service. The humans in the loop.**")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                        Text("I couldn't find a tool that even tried to measure that. So I started building one, beginning with what public records can prove. The methodology is open source because **a transparency framework that hides its own math would be hypocritical.**")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                        Text("Don't panic.")
                            .font(.system(size: 16, weight: .bold, design: .serif))
                            .foregroundColor(.hiNavy)
                            .padding(.top, 6)
                        Text("Every journey starts somewhere. The data will get better. The gaps will get filled. The companies will adapt. That's the point.")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                    }.padding().frame(maxWidth: .infinity, alignment: .leading)
                     .background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 8 — Data Sources
                    VStack(alignment: .leading, spacing: 12) {
                        Text("Data Sources")
                            .font(.system(size: 18, weight: .bold, design: .serif))
                            .foregroundColor(.hiNavy)
                        Text("Scored: SEC filings (annual reports, proxy statements, late and corrected reports), OSHA injury records, EPA greenhouse gas and toxic release reports, CFPB complaints, and Have I Been Pwned breach records. Shown, not scored: federal contracts from USAspending.gov, job cuts, buybacks, cleanup money and tax credits from SEC filings, EPA fines, and foundation gifts from IRS returns.")
                            .font(.system(size: 12))
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                        Text("No company can pay for a score or to change one.")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundColor(.hiNavy)
                    }.padding().background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 9 — Coming Soon (UPDATED)
                    VStack(alignment: .leading, spacing: 12) {
                        Text("Coming Soon")
                            .font(.system(size: 15, weight: .bold))
                            .foregroundColor(.hiNavy)
                        Text("On the roadmap. Not yet built.")
                            .font(.system(size: 11))
                            .foregroundColor(.secondary)
                            .padding(.bottom, 2)
                        comingSoonRow(icon: "barcode.viewfinder", title: "Barcode Scanner", desc: "Scan any product in-store")
                        comingSoonRow(icon: "doc.text.viewfinder", title: "Document Scanner", desc: "Know what you're signing")
                        comingSoonRow(icon: "square.and.arrow.up", title: "Share Cards", desc: "Spread the balance")
                        comingSoonRow(icon: "bell.fill", title: "Heartbeat Alerts", desc: "Know when a score moves")
                    }.padding().background(Color.hiSystemBg).cornerRadius(16)
                    
                    // SECTION 10 — Get in Touch
                    VStack(spacing: 12) {
                        Text("Get in Touch")
                            .font(.system(size: 15, weight: .bold))
                            .foregroundColor(.hiNavy)
                        Link(destination: URL(string: "mailto:hi@thehibalance.org")!) {
                            HStack(spacing: 8) {
                                Image(systemName: "envelope.fill").foregroundColor(.hiGold)
                                Text("hi@thehibalance.org").font(.system(size: 14, weight: .medium))
                            }
                        }
                        Link(destination: URL(string: "https://thehibalance.org")!) {
                            HStack(spacing: 8) {
                                Image(systemName: "globe").foregroundColor(.hiGold)
                                Text("thehibalance.org").font(.system(size: 14, weight: .medium))
                            }
                        }
                        Link(destination: URL(string: "https://github.com/thehibalance/hi")!) {
                            HStack(spacing: 8) {
                                Image(systemName: "chevron.left.forwardslash.chevron.right").foregroundColor(.hiGold)
                                Text("github.com/thehibalance/hi").font(.system(size: 14, weight: .medium))
                            }
                        }
                        Link(destination: URL(string: "https://morfinnovations.com")!) {
                            HStack(spacing: 8) {
                                Image(systemName: "sparkles").foregroundColor(.hiGold)
                                Text("Our other projects: morfinnovations.com").font(.system(size: 14, weight: .medium))
                            }
                        }
                    }.padding().background(Color.hiSystemBg).cornerRadius(16)
                    
                    // Footer
                    VStack(spacing: 8) {
                        Text("The HI Balance™ · Patent Pending · HI Grade™")
                            .font(.system(size: 11)).foregroundColor(.secondary)
                        Text("Morf Innovations LLC")
                            .font(.system(size: 11)).foregroundColor(.secondary)
                        Text("Gold HI Grade requires all 5 HUMAN dimensions measured and at 60 or higher. Spec v1.17.0.")
                            .font(.system(size: 9))
                            .foregroundColor(.secondary.opacity(0.7))
                            .multilineTextAlignment(.center)
                            .padding(.horizontal, 16)
                            .padding(.top, 4)
                        Disclaimer().padding(.horizontal, 16)
                    }.padding(.vertical)
                    
                    Spacer(minLength: 40)
                }.padding(.horizontal)
            }
            .background(Color.hiBackground)
            .navigationTitle("About")
            .navigationBarTitleDisplayMode(.inline)
        }
    }
    
    private func statBox(_ value: String, _ label: String) -> some View {
        VStack(spacing: 4) {
            Text(value).font(.system(size: 22, weight: .heavy, design: .rounded)).foregroundColor(.hiNavy)
            Text(label).font(.system(size: 10, weight: .medium)).foregroundColor(.secondary)
        }.frame(maxWidth: .infinity).padding(.vertical, 12)
    }
    
    private func comingSoonRow(icon: String, title: String, desc: String) -> some View {
        HStack(spacing: 12) {
            Image(systemName: icon)
                .font(.system(size: 18))
                .foregroundColor(.hiGold)
                .frame(width: 28)
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundColor(.hiNavy)
                Text(desc)
                    .font(.system(size: 11))
                    .foregroundColor(.secondary)
            }
        }
    }
}
