# Next steps

What the project team still has to decide, and what can be improved next. Size: **S** small, **M** medium, **L** large.

## 1. Questions for the team

Write the answer in the last column. Until then the project uses the choice under "Now".

| # | Question | Now | Why it matters | Answer |
|---|---|---|---|---|
| 1 | What is the exact name of the journal that accepted the review paper? | "AICTE Journal of ATG" | No journal with this name was found. Copy the name from the acceptance e-mail. | ACET-2027 at Ajay Kumar Garg Engineering College, Ghaziabad, Uttar Pradesh, India was supplied; this appears to be event/location information, not the journal title. Confirm the exact journal name. |
| 2 | Will Aventra stay strictly non-commercial? | Assumed yes | Binance market data and the FinBERT model are for non-commercial use only. A paid product needs other sources. | Commercial use may be considered, but only after reviewing and meeting all provider and model licence terms. |
| 3 | Which provider keys can you get? | None | Upstox opens NSE and BSE shares, Alpha Vantage opens US shares and news for the risk score, FRED opens interest rates. Without them, shares show "Data unavailable". | Try to obtain the required keys; availability is not confirmed yet. |
| 4 | Which public e-mail address should the contact page use? | None; the page links to the repository | It goes into `VITE_CONTACT_EMAIL` and everyone can read it. | `urayushjain.gdg@gmail.com` |
| 5 | Which licence should the code have? | "To be determined" | Without a licence nobody may legally reuse the code. Ask your guide and the college first. | A patent idea/application is separate from the source-code licence. Keep the code licence undecided until the guide/college confirms the choice. |
| 6 | May the 8 unused files be deleted? `App.css`, `react.svg`, `vite.svg`, `about.png`, `hero page.png`, `hero-shadow.png`, `short-logo.png`, `public/icons.svg` | Deleted on 2026-12-24 | About 2.7 MB that nothing used. | Done: the reference check found no use. |
| 7 | May `Aventra.mp4` (38 MB) move to a GitHub Release? | In the repository until someone with GitHub access uploads it | Every clone downloads it. | Yes. On GitHub: Releases, Draft a new release, tag `v1.0`, attach the video, publish. Then change the README link and delete the file here. Old commits still contain it. |
| 8 | May old analysis runs be deleted automatically, for example all but the newest 5 per asset? | Everything is kept | The database grows by about 0.3 MB per analysis. | Keep them for research reproducibility; revisit retention if storage becomes a concern. |
| 9 | Has someone read Coinbase's data terms? | Coinbase order books are off | The crypto results of the evaluation use Coinbase price history. | No confirmation yet. Keep Coinbase order-book use off until its terms are reviewed. |
| 10 | May we add `typescript-eslint`? | Checked on 2026-12-24: not possible yet | `npm run lint` does not check TypeScript today; only the type check does. | Yes. `typescript-eslint` 8.77 supports TypeScript below 6.1 and Aventra uses 7, so it waits for a version that supports TypeScript 7. |
| 11 | Which source may provide company ownership relationships, financials and business details for the subsidiaries feature? | [GLEIF](https://www.gleif.org/en/about/open-data): free, no key, CC0 licence, commercial use allowed, updated daily | It lists companies with a Legal Entity Identifier that report their accounting parent. It has no revenue, profit or ownership percentages. | Chosen on 2026-12-24 after checking access and licence. **Still open:** a source for financial figures. |
| 12 | Which relationships should the company view include? | Direct parent, top parent and direct subsidiaries; indirect ones as a number | The source has no associates, joint ventures or percentages, and the page says so. | Please confirm that this is enough, or name a licensed source for the rest. |

## 2. New features, best first

**Built on 2026-12-24:** company subsidiaries (`/companies`), "Unusual today" (`/today`), "Asset or market?", watched assets with "new since your last visit", and event replay (`/replay`).

| # | Feature | What the user gets | Size | Needs |
|---|---|---|---|---|
| 1 | **Financial figures for companies** | Revenue, profit and ownership percentages on the company page | L | A licensed source; GLEIF has none of these |
| 2 | **Company filings as events** | SEC 8-K filings on the timeline of US companies | M | A contact address for the SEC, and a key for US share prices |
| 3 | **Analyst feedback** | "Useful" or "not useful" on an alert, stored for a later study | M | A decision on who may write |
| 4 | **Hindi explanation** | The verdict and the evidence in Hindi | M | A translation checked by a person |
| 5 | **Intraday view for crypto** | The same method on hourly data | L | A new evaluation; the current results are for daily data only |

## 3. Research work

| # | Work | Why |
|---|---|---|
| 1 | **User study with 10 to 15 people**: can they answer "is this unusual, and why?" faster and more correctly than with a price chart? | No result shows yet that the explanations help people. This is the strongest addition for the project. |
| 2 | Evaluation on shares | All results so far are for crypto, forex and Indian mutual funds. |
| 3 | Test the order-book patterns on labelled real cases | So far the rules are checked only with simulated data that we made. |
| 4 | Test news linking for Indian companies | We have not measured how often an article is linked to the wrong company. |
| 5 | Calibrate the weights of the product and test them on new data | The product uses default weights; EXP-04 tested others only as an experiment. |

## 4. Technical improvements

| # | Improvement | Size |
|---|---|---|
| 1 | Show the real pipeline stage while an analysis runs (fetching, comparing, reading news) | M |
| 2 | Send the daily series as columns: smaller answers for slow phones | M |
| 3 | A login and roles, if others should use the server | L |
| 4 | A second provider for each asset class, with a visible note when they disagree | M |
| 5 | Automatic accessibility and screenshot tests in CI | M |
