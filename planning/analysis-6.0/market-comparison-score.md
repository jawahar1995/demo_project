# Analysis 6.0 - Market comparison score

> **Scope.** Competitive planning artifact for Greenlight in the AI-assisted
> end-to-end test automation, self-healing QA, visual regression, and QA
> orchestration market.
>
> **Prepared:** 2026-06-13
>
> **Method.** Desk research from official vendor pages, public pricing pages,
> G2 review summaries, and prior Greenlight planning docs. Scores are
> directional planning inputs, not audited hands-on benchmark results.

---

## 1. Executive summary

Greenlight is competing against two different markets at once:

1. **AI-native/codeless E2E testing platforms** such as Mabl, Testim,
   Functionize, Reflect, Katalon, LambdaTest KaneAI, and BrowserStack Low Code
   Automation.
2. **Specialized or developer-native test stacks** such as Applitools for
   Visual AI and Playwright plus GitHub Copilot for code-first teams.

The market is moving quickly toward "agentic QA": natural-language test
creation, autonomous maintenance, AI failure summaries, visual AI, and
AI-assisted change impact analysis. Most vendors now talk about AI. Greenlight's
sharper opening is not merely "AI creates tests"; it is **sovereign,
explainable, real-browser QA that can be self-hosted, chatted with, taken over
mid-run, and audited end-to-end**.

The broadest vendors win on enterprise breadth, brand, compliance, device
coverage, and mature visual testing. Greenlight wins or can win on self-hosted
deployment, source availability, pricing transparency, human approval,
explainable healing, change-driven testing, and low-friction first test
creation.

**Planning recommendation:** do not copy every suite feature. Keep Greenlight's
position as the transparent, self-hostable, Playwright-native QA agent for teams
that need trust and control. Close only the gaps that block adoption: public
demo, cloud runbook, visual baseline UX, enterprise trust proof, and clearer
documentation.

---

## 2. Evaluation and scoring section

### 2.1 Scoring scale

| Score | Meaning |
|---:|---|
| 0-2 | Missing or immature |
| 3-4 | Present but limited |
| 5-6 | Competitive baseline |
| 7-8 | Strong implementation |
| 9-10 | Market-leading or strategic differentiator |

### 2.2 Evaluation criteria

| # | Feature name | Description | Remarks |
|---:|---|---|---|
| 1 | AI test authoring | Generates executable tests from URL, natural language, requirements, or recordings. | Core category expectation in 2026. |
| 2 | Real browser execution | Runs against real Chromium/WebKit/Firefox or real device/browser infrastructure. | DOM simulation is weaker for trust. |
| 3 | Self-healing | Repairs selectors or steps when the UI changes. | Buyers want lower maintenance, not just faster authoring. |
| 4 | Explainability and audit | Shows why tests were generated, healed, skipped, or failed. | Greenlight's strongest trust wedge. |
| 5 | Visual regression | Detects layout, rendering, image, and UI regressions with useful baseline workflows. | Applitools leads; Greenlight needs stronger UX. |
| 6 | API plus UI hybrid testing | Combines browser flows, API calls, contract assertions, and test data. | Important for modern SaaS workflows. |
| 7 | Mobile and device breadth | Native mobile, mobile web, device grids, viewport/browser coverage. | Greenlight intentionally does not fight native mobile yet. |
| 8 | CI/CD and change testing | GitHub/Azure/GitLab/Jenkins integration, PR checks, diff-aware test selection or generation. | A high-value Greenlight wedge if made visible. |
| 9 | Collaboration and chat workflows | Slack/Teams/Jira/Linear, in-thread reports, approvals, conversational status. | Market mostly does notifications; Greenlight adds inbound Teams. |
| 10 | Human-in-the-loop control | Approvals, editable plans, manual intervention during run, override/audit trails. | Important for captchas, OTP, regulated teams. |
| 11 | Enterprise admin and security | RBAC, SSO/SAML, audit logs, SOC2 posture, private cloud, data retention. | Enterprise buyers weight this heavily. |
| 12 | Deployment and data sovereignty | Self-hosting, private cloud, on-prem, source availability, BYO model/provider. | Greenlight's clearest non-feature moat. |
| 13 | Pricing transparency and cost control | Public pricing, free trial, predictable unit model, no surprise per-test costs. | Quote-only pricing creates buyer friction. |
| 14 | Ease of onboarding | Time to first useful test; no-code UX; docs; templates; recorder. | Critical for trials and demo conversion. |
| 15 | Market maturity and brand | Customer base, integrations, ecosystem, reviews, analyst presence. | Greenlight's biggest business gap. |

### 2.3 Score matrix

| Vendor | AI authoring | Browser exec | Self-heal | Explainability | Visual | API+UI | Mobile | CI/change | Chat/collab | HITL | Enterprise | Sovereignty | Pricing | Onboard | Brand | Total /150 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Greenlight** | 9 | 9 | 8 | 10 | 5 | 9 | 2 | 9 | 8 | 9 | 7 | 10 | 9 | 8 | 4 | **116** |
| Mabl | 8 | 9 | 9 | 6 | 8 | 7 | 7 | 8 | 5 | 4 | 8 | 2 | 4 | 7 | 9 | **101** |
| Testim | 7 | 9 | 8 | 6 | 6 | 6 | 8 | 7 | 4 | 4 | 9 | 3 | 3 | 7 | 8 | **95** |
| Katalon | 8 | 8 | 7 | 5 | 6 | 8 | 8 | 8 | 5 | 4 | 9 | 5 | 7 | 6 | 8 | **100** |
| Applitools | 7 | 8 | 7 | 6 | 10 | 6 | 7 | 7 | 4 | 4 | 9 | 6 | 3 | 6 | 9 | **99** |
| Functionize | 8 | 8 | 9 | 6 | 7 | 7 | 6 | 7 | 4 | 4 | 9 | 3 | 2 | 6 | 7 | **93** |
| Reflect | 7 | 8 | 6 | 5 | 6 | 7 | 6 | 7 | 4 | 5 | 6 | 2 | 7 | 9 | 7 | **89** |
| LambdaTest KaneAI | 9 | 9 | 7 | 5 | 6 | 6 | 9 | 7 | 4 | 6 | 8 | 3 | 4 | 7 | 8 | **98** |
| BrowserStack | 6 | 10 | 5 | 5 | 8 | 6 | 10 | 8 | 4 | 6 | 9 | 4 | 6 | 6 | 10 | **103** |
| Playwright + Copilot | 5 | 10 | 2 | 4 | 4 | 8 | 6 | 7 | 3 | 7 | 2 | 10 | 10 | 4 | 10 | **92** |

### 2.4 Interpretation

Greenlight's high total comes from the product thesis: real Playwright
execution, explainable AI, self-hosting, transparent pricing, and human-owned
workflows. The score is also fragile because Greenlight's brand and field
validation are immature. A buyer may still choose Mabl, BrowserStack, Katalon,
or Applitools because they have proof, sales motion, device breadth, and
enterprise procurement comfort.

The practical read is:

| Position | Vendors | What it means |
|---|---|---|
| Enterprise suite leaders | BrowserStack, Mabl, Katalon, Applitools | Strongest procurement comfort and breadth. |
| AI-native challengers | Functionize, KaneAI, Reflect, Testim | Strong authoring/maintenance story, mostly SaaS-led. |
| Developer default | Playwright + Copilot | Cheap, flexible, but manual glue and maintenance remain. |
| Greenlight wedge | Greenlight | Best for teams needing AI QA with auditability, control, and self-hosting. |

---

## 3. Competitor summary

### 3.1 Mabl

| Area | Summary |
|---|---|
| Position | AI-native continuous testing platform for web, mobile, API, accessibility, performance, and AI apps. |
| Unique workflows | Low-code authoring, cloud execution, auto-healing, failure summaries, root-cause diagnostics, integrations with CI/CD/Jira/Slack/Teams. |
| Pricing | Quote-based. Mabl says core customers get unlimited local and CI runs, unlimited cloud concurrency, and usage credits for cloud runs; free trial is available. |
| Differentiation | Mature brand, advanced auto-healing, broad all-in-one testing story, strong customer success motion. |
| Business strategy | Enterprise quality platform that absorbs more of the testing lifecycle and sells scalability plus AI maintenance savings. |
| Greenlight opportunity | Beat on self-hosting, source availability, transparent cost, explainable plan/heal audit, and human-owned approval. |

### 3.2 Testim by Tricentis

| Area | Summary |
|---|---|
| Position | AI-powered web, Salesforce, and mobile test automation platform inside the Tricentis ecosystem. |
| Unique workflows | Recorder-based low-code authoring, smart locators, Testim cloud or Selenium Grid execution, mobile cloud/grid options, Salesforce-specific locators and steps. |
| Pricing | Contact-sales model. A free Community plan exists after trial; mobile capacity and advanced packages are purchased through sales. |
| Differentiation | Smart locators, Tricentis brand, mobile support, Salesforce testing, SOC2 Type II posture. |
| Business strategy | Sell into enterprise QA organizations already comfortable with Tricentis' broader portfolio. |
| Greenlight opportunity | Win on open/self-hosted deployment, Playwright-native output, auditability, and change-driven PR workflows. |

### 3.3 Katalon True Platform

| Area | Summary |
|---|---|
| Position | Broad QA lifecycle platform covering manual testing, automation, management, execution, analytics, production insights, and AI assistance. |
| Unique workflows | No-code/low-code/full-code Katalon Studio, requirement analysis, AI test case creation, autonomous manual test execution, web/API/mobile/desktop testing, cloud and self-hosted execution. |
| Pricing | Public Team Edition pricing: Standard listed at $167 per seat/month annually or $185 monthly; first-purchase annual package shows $67 per seat/month for five seats. Enterprise is contact sales. |
| Differentiation | Breadth, desktop/mobile/API support, test management, reporting, AI agents across lifecycle. |
| Business strategy | Consolidate fragmented QA tools into one platform for teams that want breadth over a narrow best-of-breed stack. |
| Greenlight opportunity | Stay lighter, faster, Playwright-native, less proprietary, and more developer-friendly. |

### 3.4 Applitools

| Area | Summary |
|---|---|
| Position | Visual AI and intelligent testing platform with Eyes and Autonomous. |
| Unique workflows | Visual AI checkpoints, cross-browser/device visual validation, automated maintenance, no-code and code-based authoring, autonomous crawling/test creation. |
| Pricing | Custom pricing. Starter begins with 50 Test Units, unlimited users, and unlimited executions; Public Cloud and Dedicated Cloud are custom. On-prem deployment is optional for Eyes. |
| Differentiation | Category leader in visual AI; strongest at detecting meaningful UI regressions while reducing false positives. |
| Business strategy | Own the visual quality layer, then expand into broader AI-powered functional testing. |
| Greenlight opportunity | Do not try to beat Applitools on Visual AI immediately. Integrate or build "good enough" visual baselines while winning on full-stack QA orchestration and self-hosted agent workflows. |

### 3.5 Functionize

| Area | Summary |
|---|---|
| Position | Enterprise-grade AI-powered test automation cloud with natural-language, self-healing, visual, API, database, file, localization, and packaged-app testing. |
| Unique workflows | Architect/natural-language authoring, deep learning engine, SmartFix, self-healing, automation cloud, Salesforce/Workday/SAP/Oracle/Guidewire packaged app testing. |
| Pricing | Pricing page is contact-led/enterprise; public page emphasizes free trial and demo rather than a price table. |
| Differentiation | AI maintenance and enterprise packaged-app coverage. |
| Business strategy | Sell enterprise AI test automation as a managed cloud platform for complex application portfolios. |
| Greenlight opportunity | Win smaller/mid-market and self-hosted buyers who need less sales process, more control, and Playwright-native artifacts. |

### 3.6 Reflect by SmartBear

| Area | Summary |
|---|---|
| Position | No-code automated regression testing with web, API, mobile, visual, and cross-browser support. |
| Unique workflows | Cloud recorder, scheduler, video playback, network/console logs, credit-based execution, private environment testing on higher tiers. |
| Pricing | Team plan is publicly listed at $225/month with 10 users, web/API only, and 500 credits/month. Premium/Advanced/Enterprise are contact-sales with 5,000/20,000/40,000 credits. |
| Differentiation | Very fast no-code onboarding and clear entry pricing. |
| Business strategy | Product-led entry, then upsell into SmartBear's broader quality ecosystem. |
| Greenlight opportunity | Match quick first-test experience while outperforming on explainable AI generation, self-hosting, and test-as-code flexibility. |

### 3.7 LambdaTest KaneAI

| Area | Summary |
|---|---|
| Position | AI-native QA agent inside LambdaTest's broader browser/device cloud ecosystem. |
| Unique workflows | Natural-language test creation, cloud/grid execution, AI-assisted test maintenance, integration with LambdaTest's cross-browser and real-device infrastructure. |
| Pricing | Public pricing has varied by package and often routes through LambdaTest plan selection/contact sales. Treat exact KaneAI pricing as needing re-validation before quoting externally. |
| Differentiation | Strong cloud execution/device infrastructure plus AI authoring. |
| Business strategy | Attach agentic QA to a mature testing cloud so customers can create and run in one place. |
| Greenlight opportunity | Beat on self-hosting, repo-native Playwright, approval/audit workflows, and lower vendor lock-in. |

### 3.8 BrowserStack

| Area | Summary |
|---|---|
| Position | Dominant browser/device testing cloud with manual, automation, accessibility, visual/Percy, low-code automation, and AI agents. |
| Unique workflows | Real-device and browser matrix testing, Automate/App Automate, Percy visual testing, Accessibility Automation, Test Management, observability/reporting. |
| Pricing | Many public product-specific plans; BrowserStack pricing page shows product configurators and a low starting price claim, but exact cost depends on products, users, and concurrency. |
| Differentiation | Device/browser breadth, infrastructure maturity, enterprise trust, huge customer base. |
| Business strategy | Become the default cloud testing infrastructure layer, then expand upward into management, low-code, visual, and AI-assisted workflows. |
| Greenlight opportunity | Do not compete as a device cloud. Position as the brain/orchestrator that can run Playwright locally/self-hosted and later integrate with clouds when needed. |

### 3.9 Playwright + GitHub Copilot

| Area | Summary |
|---|---|
| Position | Developer-native baseline: write Playwright tests directly with AI coding assistance. |
| Unique workflows | Full code control, GitHub-native collaboration, no SaaS testing vendor required, works in any CI. |
| Pricing | Playwright is open source; Copilot and CI/cloud infrastructure costs apply separately. |
| Differentiation | Maximum flexibility and lowest vendor lock-in for engineering-heavy teams. |
| Business strategy | Not a single vendor product; it is the default DIY alternative. |
| Greenlight opportunity | Greenlight must justify itself by removing setup, maintenance, reporting, healing, and orchestration burden while keeping the benefits of Playwright artifacts. |

---

## 4. SWOT analysis

### 4.1 Greenlight SWOT

| Strengths | Weaknesses |
|---|---|
| Self-hostable and source-available. | Low brand awareness and limited public proof. |
| Real Playwright execution, not a simulated browser. | Visual regression UX trails Applitools/Mabl/Percy. |
| AI-generated plans, editable by humans. | Native mobile/device-farm story is intentionally weak. |
| Explainable healing, root-cause summaries, screenshots, failure clusters. | Enterprise trust assets such as SOC2, pen-test report, and customer logos are missing. |
| Change-driven PR/commit testing and Teams chat agent are unusual differentiators. | Needs public demo, cloud deployment hardening, and more E2E verification. |
| Transparent/no per-test pricing thesis. | Support and customer success motion are not proven. |

| Opportunities | Threats |
|---|---|
| Buyers are frustrated by black-box AI, high pricing, and vendor lock-in. | Larger vendors can copy "agentic QA" messaging quickly. |
| AI coding tools increase app change velocity, increasing regression demand. | BrowserStack/LambdaTest can bundle AI authoring with massive infrastructure. |
| Regulated teams may prefer self-hosted screenshots, traces, and credentials. | Applitools owns visual trust and could expand deeper into full E2E. |
| Teams chat/PR-native workflows can become a memorable demo wedge. | Open-source Playwright plus Copilot remains a cheap alternative. |
| Mid-market teams need power without enterprise sales friction. | If Greenlight's own reliability is weak, the QA product loses credibility fast. |

### 4.2 Market-level SWOT

| Strengths | Weaknesses |
|---|---|
| Clear buyer pain: manual regression, flaky tests, slow releases, maintenance burden. | Many products sound similar: "AI creates and heals tests." |
| CI/CD adoption makes automated QA easier to justify. | Enterprise suites can be expensive, complex, and slow to implement. |
| AI can reduce authoring cost and make non-SDETs productive. | Hallucinated tests, false confidence, and unclear AI decisions create risk. |

| Opportunities | Threats |
|---|---|
| Agentic testing can connect requirements, code changes, generated tests, execution, and bug filing. | Security/privacy concerns may slow adoption where screenshots and credentials are sensitive. |
| Visual, accessibility, performance, API, and functional testing are converging. | Per-credit/per-test pricing may make teams ration QA instead of expanding coverage. |
| AI code generation increases need for automated quality gates. | Tool sprawl and suite consolidation can squeeze niche products. |

---

## 5. Disruptive technology forces

| Force | Impact on the market | Implication for Greenlight |
|---|---|---|
| Agentic AI | Vendors are moving from passive assistants to agents that generate, execute, diagnose, and repair tests. | Greenlight should emphasize governed autonomy: propose, run, explain, and audit. |
| AI coding agents | Faster code generation creates more unreviewed behavior changes and more regression risk. | Change-driven testing should become a flagship workflow. |
| Multimodal/vision models | Failure screenshots, UI screenshots, and visual diffs can feed AI triage and self-healing. | Strengthen vision-grounded healing and visual baseline review. |
| Browser automation primitives | Playwright/CDP make real-browser automation more reliable and observable. | Stay Playwright-native; do not invent a proprietary runner unless necessary. |
| RAG and codebase context | Test generation can be grounded in app docs, DOM snapshots, OpenAPI specs, PR diffs, and historical failures. | Build richer project memory and traceability from source to test. |
| Local/private AI | Enterprises want AI without leaking screenshots, credentials, logs, or source code. | Self-hosting plus BYO model/provider is a durable wedge. |
| Test impact analysis | Test selection/generation from changed code reduces CI cost and test noise. | Greenlight already has a wedge; productize it with UI and proof. |
| Model Context Protocol and tool ecosystems | Agents can safely call structured tools when permissions and logs are clear. | Treat every QA action as a governed tool call with audit trails. |

---

## 6. Trends in the market

1. **"AI testing" is becoming table stakes.** Mabl, Testim, Katalon,
   Functionize, Applitools, LambdaTest, BrowserStack, and SmartBear all now
   position around AI-assisted creation, execution, maintenance, or analysis.
2. **The message is shifting from low-code to agentic.** Vendors increasingly
   sell autonomous test generation, recovery, and failure analysis instead of
   just record/playback.
3. **Visual, accessibility, performance, API, and functional tests are
   converging.** Buyers want one quality signal in CI, not five isolated tools.
4. **Pricing is bifurcating.** Reflect and Katalon publish entry pricing;
   Mabl, Testim, Applitools, and Functionize stay mostly quote-based.
5. **Enterprise buyers still prize compliance and procurement comfort.** SOC2,
   SSO, audit logs, data retention, private cloud, and support matter as much
   as AI demos.
6. **Self-hosting/privacy is becoming more valuable.** AI testing touches
   screenshots, source code, credentials, customer-like data, and traces.
7. **AI test output needs human review.** The winning workflows will not hide
   AI decisions; they will make generated tests easy to inspect, edit, approve,
   and roll back.
8. **Device clouds are not going away.** BrowserStack and LambdaTest remain
   hard to beat on device/browser coverage; orchestration products should
   integrate rather than duplicate this infrastructure.
9. **Reviewers still complain about speed, setup, complexity, and price.**
   Even well-liked tools create friction when setup is hard, tests run slowly,
   or pricing feels opaque.

---

## 7. Customer pain points and product reviews

### 7.1 Common buyer pain points

| Pain point | What buyers are really saying | Product implication |
|---|---|---|
| Test maintenance is expensive | UI changes break selectors and force engineers into low-value repair work. | Self-healing must be reliable and explain what changed. |
| First setup takes too long | Tools promise no-code but still need configuration, environments, credentials, and test data. | Onboarding must produce a useful first run quickly. |
| AI output is not trusted | Generated tests may be shallow, flaky, or impossible to debug. | Show source, screenshots, rationale, and approval gates. |
| Execution is slow | Cloud runs or large suites delay CI feedback. | Prioritize targeted change testing, parallelism, and quick local/CI runs. |
| Pricing is opaque or high | Teams cannot predict cost at higher coverage. | Transparent deployment-based pricing is a differentiator. |
| Enterprise tools are heavy | Broad suites add process, proprietary artifacts, and admin overhead. | Keep Greenlight focused and Playwright-native. |
| Visual testing creates noise | Pixel diffs can be noisy; AI visual tools can be costly. | Offer stable baseline UX and region ignores before overbuilding ML. |
| Vendor lock-in | Buyers fear losing tests or being forced into a cloud. | Exportable Playwright and self-hosting reduce switching anxiety. |

### 7.2 Review signals by vendor

| Vendor | Public review signal | Common praise | Common complaints |
|---|---|---|---|
| Mabl | G2 shows 4.4/5 from 40 reviews. | Ease of use, reduced maintenance, coverage growth, support. | Slow cloud execution, complexity, limited flexibility for custom workflows, high perceived cost. |
| Testim | G2 page shows 4.5/5 from a small review set. | Smart locators, cross-browser/device coverage, easy integration. | Slow execution at scale, pricing can be high for small teams. |
| Katalon | G2 shows 4.4/5 from 222 reviews. | Broad platform, unified lifecycle, AI assistant, many test types. | Can feel heavy; proprietary ecosystem and setup depth may overwhelm smaller teams. |
| Applitools | G2 shows 4.4/5 from 68 reviews. | Accurate visual testing, integration with existing automation, efficiency gains. | Expensive, complex initial setup, UI/learning curve complaints. |
| Reflect | Public positioning emphasizes first test in 2 minutes and no setup. | Fast no-code onboarding and clear entry plan. | Credit limits, mobile/private environment features reserved for higher tiers or add-ons. |
| Functionize | Enterprise AI automation positioning. | Breadth, self-healing, AI editing, packaged-app support. | Quote-led sales and enterprise complexity may deter smaller teams. |
| BrowserStack | Very large review base and brand trust. | Device/browser coverage, infrastructure reliability, enterprise maturity. | Product fragmentation and cost can rise across modules/concurrency. |

---

## 8. Overall complaints across these products

The recurring complaints are remarkably consistent:

1. **"It was supposed to save time, but setup took too long."**
   AI testing tools still require environments, auth, selectors, data, CI
   setup, and debugging.
2. **"It works for simple paths, then gets hard for custom flows."**
   Low-code tools are strongest on mainstream web flows and weakest on complex
   business logic, edge cases, custom JS, third-party widgets, OTP/captcha, and
   flaky staging systems.
3. **"The cloud is slow or expensive at scale."**
   Cloud execution and credit/concurrency models become painful as coverage
   grows.
4. **"The AI is a black box."**
   Teams need to know why a step changed, why a selector healed, and why a test
   was generated.
5. **"Pricing is hard to forecast."**
   Quote-only, credits, test units, add-ons, and concurrency make budgeting
   difficult.
6. **"Visual testing is powerful but noisy or costly."**
   Best-in-class visual AI is expensive; simple pixel diffing is noisy.
7. **"Suites are broad but heavy."**
   Enterprise platforms solve many problems but can introduce process overhead
   and lock-in.

For Greenlight, these complaints translate into product rules:

| Complaint | Greenlight response |
|---|---|
| Setup is hard | Keep first test under 5 minutes; ship templates and demo targets. |
| Custom flows break low-code tools | Keep Playwright-native escape hatches and code/export paths. |
| Cloud is slow/expensive | Support self-hosted runs, local/CI execution, targeted PR tests, and transparent cost. |
| AI is black-box | Show generated rationale, selectors, screenshots, root cause, and approval actions. |
| Visual testing noise | Build pragmatic baseline controls before claiming Applitools parity. |
| Suite bloat | Stay focused on E2E QA orchestration instead of becoming a full ALM suite. |

---

## 9. AI opinion

Greenlight should not position itself as "Mabl, but cheaper" or "Katalon, but
open." Those are reactive stories. The stronger story is:

> **Greenlight is the AI QA agent for teams that need proof, control, and
> ownership: it writes Playwright tests from a URL or change, runs them in a
> real browser, explains failures and heals, asks for approval before risky
> actions, and can live on your infrastructure.**

The market is crowded, but most competitors cluster around one of three poles:
enterprise suite, device cloud, or codeless recorder. Greenlight's wedge is the
combination of **agentic workflow + real Playwright + self-hosted trust +
auditability**.

Near-term priorities should be brutally practical:

1. **Make the differentiators visible.** Record and document change-driven
   testing, Teams chat, take-control, and vision-grounded healing.
2. **Close trust gaps before chasing breadth.** Run the cloud deployment
   playbook, produce a staged demo, document security posture, and reduce known
   test debt.
3. **Improve visual regression UX enough to stop losing deals.** Do baseline
   review, ignore regions, diff grouping, and actionable failure summaries
   before attempting full Visual AI parity.
4. **Keep pricing simple.** Avoid per-test pricing. It directly fights the
   buyer's desire to expand coverage.
5. **Lean into human-owned autonomy.** The best AI QA product in this segment
   will not be the one that hides the most. It will be the one that gives the
   user confidence to let the machine do more because every action is visible,
   reversible, and explainable.

---

## 10. Sources and references

### Official vendor sources

- Mabl pricing and capabilities: <https://www.mabl.com/pricing>
- Testim pricing and capabilities: <https://www.testim.io/pricing/>
- Katalon pricing and capabilities: <https://katalon.com/pricing>
- Applitools pricing and capabilities: <https://applitools.com/platform-pricing/>
- Functionize pricing/product positioning: <https://www.functionize.com/pricing>
- Reflect pricing: <https://reflect.run/pricing/>
- BrowserStack pricing/products: <https://www.browserstack.com/pricing>

### Review sources

- G2 Mabl reviews: <https://www.g2.com/products/mabl/reviews>
- G2 Testim reviews: <https://www.g2.com/products/testim/reviews>
- G2 Katalon True Platform reviews: <https://www.g2.com/products/katalon-true-platform/reviews>
- G2 Applitools reviews: <https://www.g2.com/products/applitools/reviews>

### Research and trend sources

- "The Rise of Agentic Testing: Multi-Agent Systems for Robust Software
  Quality Assurance" (arXiv, 2026): <https://arxiv.org/abs/2601.02454>
- "AI-Driven Test Case Generation from Natural Language Requirements: A Survey
  of Techniques and Research Gaps" (arXiv, 2026):
  <https://arxiv.org/abs/2606.06563>
- "Agentic RAG for Software Testing with Hybrid Vector-Graph and Multi-Agent
  Orchestration" (arXiv, 2025): <https://arxiv.org/abs/2510.10824>

### Internal Greenlight context

- `README.md`
- `ROADMAP.md`
- `planning/analysis-5.0/market-research.md`
- `planning/analysis-2.0/02-competitive-position.md`
- `planning/analysis/competitors/*.txt`
