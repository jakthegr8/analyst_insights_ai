"""The ten sample reports: invented companies, invented figures, invented views.

Every name starts with "Sample" and every ticker with "ZZ". A rating word is never written
here: `rating(order)` reads it from the rating scale file. What each report is built to
show: docs/specs/02-interfaces-and-fakes.md. `fixtures/build.py` turns this into files.
"""

from fixtures.build import Box, Break, F, H, P, Report, Side, T, rating_name, rating_scale

RAIL, PIPELINES, BANK, ZINC = "ZZRL:XZZA", "ZZPL:XZZA", "ZZBK:XZZA", "ZZ:XZZA"


def rating(order: int) -> str:
    return rating_name(order)


# RPT000123 and RPT000202 both hold this paragraph, word for word.
SHARED_PARAGRAPH = P(
    "Freight in Region A moves by rail, by pipeline and by road. Rail carries most of the "
    "grain, the fertiliser and the metals. Pipelines carry most of the crude oil and the "
    "natural gas. The regulator of Region A reviews the tariffs of both networks every five "
    "years, and the next review ends in 2027."
)


def disclosures(table: int, *company_lines: str) -> tuple[H | P | T, ...]:
    """The disclosure parts: the rating scale, the notes on companies, the distribution."""
    scale = rating_scale()
    shares = ("40%", "45%", "15%", "0%")
    return (
        H("Disclosures"),
        H("Rating scale", 2),
        P(" ".join(f"{r['name']} ({r['code']}): {r['meaning']}" for r in scale)),
        H("Company disclosures", 2),
        P(" ".join(company_lines)),
        H("Distribution of ratings", 2),
        T(
            f"Table {table}: Distribution of ratings as of 2025-06-30",
            (
                ("Rating", "Share of companies"),
                *((r["name"], share) for r, share in zip(scale, shares, strict=True)),
            ),
        ),
    )


LEGAL = (
    Break(),
    H("Legal notice"),
    P(
        "This document is a sample. It was written to test software. The companies, the "
        "figures and the views in it are invented, and nobody may act on them. It is not "
        "investment research and it is not an offer to deal in a security."
    ),
    P(
        "A sample document may be copied inside the project that it belongs to. It may not "
        "be given to a client or to the public. The publisher of a real report would state "
        "here the laws that apply to it in each place where it is read."
    ),
    P(
        "Past results say nothing certain about later results. A forecast is an opinion at "
        "the date of the document and may change with no notice. The value of a security "
        "can fall as well as rise."
    ),
)


def monthly_carloads() -> T:
    """Ten years of months by eight columns: over the cap of one passage, however it is counted."""
    header = ("Month", "Grain", "Fertiliser", "Coal", "Metals", "Crude oil", "Intermodal", "Total")
    rows = []
    for index in range(120):
        year, month = 2015 + (index + 7) // 12, (index + 7) % 12 + 1
        cells = [
            210 + (index * 7) % 45,
            96 + (index * 5) % 23,
            240 - index + (index * 3) % 11,
            74 + (index * 11) % 19,
            41 + (index * 13) % 17,
            260 + index * 2 + (index * 17) % 29,
        ]
        rows.append((f"{year}-{month:02d}", *(str(cell) for cell in cells), str(sum(cells))))
    return T("Table 1: Monthly carloads by type of freight (thousands)", (header, *rows))


def freight_outlook() -> tuple[P, ...]:
    """Six paragraphs, one for each type of freight: a section that is longer than one passage."""
    kinds = (
        ("Grain", 2710, 4.1, 3.2, "the harvest of 2025 was 6% above the five-year average"),
        ("Fertiliser", 1204, 2.6, 2.0, "two new plants in the north of Region A start in 2026"),
        ("Coal", 1688, -5.4, -6.0, "three power stations close between 2026 and 2028"),
        ("Metals", 951, 1.8, 2.4, "a new smelter in the east of Region A opens in 2026"),
        ("Crude oil", 498, -9.2, -30.0, "a new pipeline in the west took freight from rail"),
        ("Intermodal", 3342, -1.5, 1.0, "two large customers moved freight to road haulage"),
    )
    paragraphs = []
    for name, carloads, change, forecast, reason in kinds:
        direction = "rose" if change > 0 else "fell"
        outlook = "a rise" if forecast > 0 else "a fall"
        paragraphs.append(
            P(
                f"{name} carloads in Region A {direction} {abs(change)}% in the 12 months to "
                f"June 2025, to {carloads:,} thousand. The reason is that {reason}. Our "
                f"forecast for 2026 is {outlook} of {abs(forecast)}%. The railways of Region A "
                f"carried {name.lower()} over an average distance of {900 + carloads % 400} "
                f"kilometres, and the average revenue for each carload was "
                f"${2100 + carloads % 900:,}. A change of 1% in {name.lower()} carloads moves "
                f"the revenue of the sector by about ${carloads * 21 // 1000} million a year. "
                f"The share of {name.lower()} in all rail freight of Region A was "
                f"{carloads * 100 // 10393}% in the same period, and the regulator has set no "
                f"new rule for this type of freight since 2022."
            )
        )
    return tuple(paragraphs)


REPORTS = [
    Report(
        document_id="RPT000123",
        report_reason="Earnings update",
        title="ZZRL: Volume recovery supports a higher multiple",
        doc_kind="Company report",
        research_area="equity",
        published_at="2025-09-25T11:30:00Z",
        analyst_key="an_01",
        region="Region A",
        company_key=RAIL,
        sector="Transportation",
        box=Box(rating_order=1, price_target="$36.00", price="$30.00", price_date="2025-09-24"),
        body=(
            H("Summary"),
            P(
                "Volumes at Sample Rail Co. (ZZRL) rose more than we forecast in the second "
                "quarter of 2025, and the recovery of bulk freight now shows in three of its "
                f"four corridors. We move our rating to {rating(1)} from {rating(2)} and raise "
                "our price target to $36.00 from $34.00. Carloads rose 6.2% on a year earlier, "
                "against our forecast of 4.0%. We raise our 2026 EBITDA estimate by 3% to "
                "$1,240 million. The main risks are a weak grain harvest and the wage talks of "
                "early 2026."
            ),
            Break(),
            H("Volumes"),
            P(
                "Carloads rose 6.2% on a year earlier in the second quarter of 2025, the first "
                "rise in five quarters. Bulk freight led the recovery: grain carloads rose "
                "11.4% and fertiliser carloads rose 8.3%. Intermodal volumes fell 1.5%, because "
                "two customers moved freight to road haulage in the east of Region A."
            ),
            P(
                "The operating margin rose to 39% from 37% a year earlier, as the fixed costs "
                "of the network were spread over more carloads. Fuel costs fell 4% and staff "
                "costs rose 2%."
            ),
            T(
                "Table 1: Results and estimates",
                (
                    ("$ millions", "2024", "2025E", "2026E"),
                    ("Revenue", "3,410", "3,620", "3,845"),
                    ("EBITDA", "1,120", "1,185", "1,240"),
                    ("Net income", "512", "548", "590"),
                    ("Capital spending", "640", "655", "660"),
                ),
            ),
            H("Pricing"),
            P(
                "Base tariffs rose 3.5% in July 2025, the largest rise since 2022. About 60% of "
                "the contracts by revenue come up for renewal before the end of 2026, and the "
                "first renewals of this year were signed at rates 4% to 5% above the old ones."
            ),
            P(
                "Crude oil by rail stays a small business for the company. Sample Pipelines Co. "
                "(ZZPL) opened a new pipeline in the west of Region A in May 2025, and our "
                "forecast for crude carloads in 2026 is a fall of about 30%."
            ),
            Break(),
            H("Valuation"),
            P(
                "We raise our target to $36.00 from $34.00 and apply 11.5x to our 2026 EBITDA "
                "estimate. The multiple was 11.0x before, and 11.5x is the average of the last "
                "five years for the railways of Region A. The target implies a total return of "
                "22% from the closing price of $30.00 on 2025-09-24, with a dividend yield of "
                "2%."
            ),
            H("Risks"),
            P(
                "The main risks to our target are a grain harvest below the five-year average, "
                "the wage talks of early 2026 and a slow recovery of intermodal volumes. A "
                "fall of 1% in carloads lowers our 2026 EBITDA estimate by about $14 million."
            ),
            H("Industry background"),
            SHARED_PARAGRAPH,
            Break(),
            *disclosures(
                2,
                "Analyst A certifies that the views in this document are the analyst's own.",
                "The publisher received no fee from Sample Rail Co. in the last 12 months.",
            ),
            *LEGAL,
        ),
    ),
    Report(
        document_id="RPT000124",
        report_reason="Target change",
        title="ZZRL: Target raised after the September traffic data",
        doc_kind="Company report",
        research_area="equity",
        published_at="2025-09-26T06:00:00Z",
        analyst_key="an_01",
        region="Region A",
        company_key=RAIL,
        sector="Transportation",
        box=Box(rating_order=1, price_target="$38.00", price="$30.40", price_date="2025-09-25"),
        web_price_target="$37.00",
        body=(
            H("September traffic"),
            P(
                "Weekly carloads of Sample Rail Co. (ZZRL) rose 7.9% on a year earlier in the "
                "four weeks to 2025-09-20, after a rise of 6.2% in the second quarter. Grain "
                "carloads rose 13.0% as the harvest started two weeks early. Intermodal "
                "volumes were flat, the first month without a fall since January 2025."
            ),
            H("Estimates"),
            P(
                "We raise our 2026 revenue estimate by 1% to $3,885 million and our 2026 "
                "EBITDA estimate by 2% to $1,265 million. Our 2025 estimates do not change."
            ),
            T(
                "Table 1: Estimates after the September data",
                (
                    ("$ millions", "2025E", "2026E old", "2026E new"),
                    ("Revenue", "3,620", "3,845", "3,885"),
                    ("EBITDA", "1,185", "1,240", "1,265"),
                    ("Net income", "548", "590", "604"),
                ),
            ),
            Break(),
            H("Valuation"),
            P(
                "We raise our target to $38.00 from $36.00 and apply 12.0x to our 2026 EBITDA "
                "estimate of $1,265 million. The higher multiple reflects two quarters of "
                "volume growth above 6%. The target implies a total return of 27% from the "
                "closing price of $30.40 on 2025-09-25, with a dividend yield of 2%."
            ),
            H("Risks"),
            P(
                "An early harvest moves grain carloads from the fourth quarter into the third "
                "quarter, so the growth of September may not last. The wage talks of early "
                "2026 are the second risk."
            ),
        ),
    ),
    Report(
        document_id="RPT000125",
        report_reason="Company update",
        title="ZZRL: Notes from the investor day",
        doc_kind="Company report",
        research_area="equity",
        published_at="2025-08-07T12:00:00Z",
        analyst_key="an_01",
        region="Region A",
        company_key=RAIL,
        sector="Transportation",
        box=Box(rating_order=2, price_target="$34.00", price="$29.10", price_date="2025-08-06"),
        body=(
            H("Key points"),
            P(
                "The network of Sample Rail Co. (ZZRL) can carry 10% more carloads with no new "
                "track. Capital spending stays near $650 million a year until 2027. We keep "
                "our price target of $34.00."
            ),
            H("What management said"),
            P(
                "Management said that the network can carry 10% more carloads with no new "
                "track. The CFO said that capital spending stays near $650 million a year "
                "until 2027. Management expects the operating margin to reach 40% in 2026. On "
                "the call, the CEO said that the company plans no large purchase of another "
                "company."
            ),
            H("Questions and answers"),
            P(
                "The CFO said that the dividend will grow in line with earnings. We think that "
                "the dividend can grow faster, because free cash flow covers it 2.1 times. "
                "Management said that the wage talks start in February 2026. According to "
                "industry data, wages in the sector rose 4.2% in 2025."
            ),
            Break(),
            H("Traffic"),
            P(
                "Weekly carloads have risen since March 2025, after two years of decline. The "
                "chart shows the weekly figures of the company."
            ),
            F("Figure 1: Weekly carloads of Sample Rail Co., 2023 to 2025 (thousands)"),
            H("Monthly volumes"),
            P(
                "The table gives the monthly carloads of the last ten years for each type of "
                "freight. Intermodal is the largest type, and coal has fallen in every year."
            ),
            monthly_carloads(),
        ),
    ),
    Report(
        document_id="RPT000201",
        report_reason="Earnings update",
        title="ZZPL: A steady year for throughput",
        doc_kind="Company report",
        research_area="equity",
        published_at="2024-06-12T10:00:00Z",
        analyst_key="an_01",
        region="Region A",
        company_key=PIPELINES,
        sector="Energy",
        box=Box(rating_order=2, price_target="$49.00", price="$47.20", price_date="2024-06-11"),
        web="mhtml",
        body=(
            H("Throughput"),
            P(
                "Throughput at Sample Pipelines Co. (ZZPL) rose 2.1% in 2023 to 1.84 million "
                "barrels a day, and our forecast for 2024 is a rise of 1.5%. Crude oil made up "
                "70% of the volume and natural gas liquids the rest."
            ),
            H("Tariffs"),
            P(
                "About 85% of the revenue comes from contracts of ten years or more with fixed "
                "tariffs that rise with inflation. The regulator of Region A set the tariffs "
                "of the other 15% in 2022, and its next review ends in 2027."
            ),
            H("Valuation"),
            P(
                "Our target of $49.00 applies 10.0x to our 2025 EBITDA estimate of $2,050 "
                "million. The target implies a total return of 9% from the closing price of "
                "$47.20 on 2024-06-11, with a dividend yield of 5%."
            ),
            H("Risks"),
            P(
                "The main risks are a lower tariff after the review of 2027 and a delay of "
                "the new pipeline in the west of Region A, which is due to open in 2025."
            ),
        ),
    ),
    Report(
        document_id="RPT000202",
        report_reason="Company update",
        title="ZZPL: New pipeline opens in the west",
        doc_kind="Company report",
        research_area="equity",
        published_at="2025-08-14T09:30:00Z",
        analyst_key="an_01",
        region="Region A",
        company_key=PIPELINES,
        sector="Energy",
        box=Box(rating_order=2, price_target="$52.00", price="$49.50", price_date="2025-08-13"),
        body=(
            H("New pipeline"),
            P(
                "The new pipeline of Sample Pipelines Co. (ZZPL) in the west of Region A "
                "opened in May 2025, four months late. It carried 210 thousand barrels a day "
                "in July 2025, which is 70% of its capacity of 300 thousand barrels a day."
            ),
            P(
                "We raise our 2026 EBITDA estimate by 4% to $2,210 million, because the "
                "pipeline fills faster than we forecast."
            ),
            H("Valuation"),
            P(
                "We raise our target to $52.00 from $49.00 and apply 10.0x to our 2026 EBITDA "
                "estimate of $2,210 million. The target implies a total return of 10% from "
                "the closing price of $49.50 on 2025-08-13, with a dividend yield of 5%."
            ),
            H("Industry background"),
            SHARED_PARAGRAPH,
            H("Risks"),
            P(
                "The main risks are a lower tariff after the review of 2027 and a fall in the "
                "output of crude oil in the west of Region A."
            ),
        ),
    ),
    Report(
        document_id="RPT000301",
        report_reason="Earnings update",
        title="ZZBK: Loan growth slows",
        doc_kind="Company report",
        research_area="equity",
        published_at="2025-07-22T08:00:00Z",
        analyst_key="an_02",
        region="Region B",
        company_key=BANK,
        sector="Banks",
        box=Box(rating_order=3, price_target="$15.00", price="$18.60", price_date="2025-07-21"),
        body=(
            H("Loans"),
            P(
                "Loans at Sample Bank Co. (ZZBK) grew 1.2% on a year earlier in the second "
                "quarter of 2025, after 4.8% in 2024. Loans to companies fell 0.6%, and home "
                "loans grew 3.1%."
            ),
            H("Margins"),
            P(
                "The net interest margin fell to 2.35% from 2.60% a year earlier, as deposit "
                "rates rose faster than loan rates. Our forecast for 2026 is a margin of 2.20%."
            ),
            H("Valuation"),
            P(
                "Our target of $15.00 applies 0.8x to our 2026 book value estimate of $18.75 "
                "a share. The closing price was $18.60 on 2025-07-21."
            ),
            H("Risks"),
            P(
                "The main risk to our view is a fall in deposit rates, which would lift the "
                "margin. A rise of 0.10 percentage points in the margin adds about 6% to our "
                "2026 earnings estimate."
            ),
        ),
    ),
    Report(
        document_id="RPT000401",
        title="ZZ: A first look at the new mine",
        doc_kind="Company report",
        research_area="equity",
        published_at="2025-09-12T00:00:00Z",
        analyst_key="an_02",
        region="Region B",
        company_key=ZINC,
        sector="Materials",
        box=Box(
            rating_order=4, price_target=None, price="$4.20", price_date="2025-09-11", horizon=None
        ),
        web=None,
        publishing_record=False,
        body=(
            H("The mine"),
            P(
                "Sample Zinc Co. (ZZ) plans to open a new zinc mine in the north of Region B "
                "in 2027. The mine would lift the output of the company to 310 thousand "
                "tonnes a year from 240 thousand tonnes in 2024."
            ),
            H("Costs"),
            P(
                "The plan of ZZ gives a cash cost of $0.85 for each pound of zinc, against "
                "$0.98 at the two mines that work today. The cost of building the mine is "
                "$420 million, of which $150 million is spent."
            ),
            H("What we watch"),
            P(
                "The mine needs a water permit, and the decision is due in the first half of "
                "2026. The closing price was $4.20 on 2025-09-11."
            ),
        ),
    ),
    Report(
        document_id="RPT000501",
        report_reason="Industry update",
        industry="Freight",
        title="Region A and Region B: what higher rates mean for freight and for banks",
        doc_kind="Sector note",
        research_area="equity",
        published_at="2025-09-10T08:00:00Z",
        analyst_key="an_01",
        region="Region A",
        sector="Transportation",
        body=(
            H("Overview"),
            P(
                "Interest rates in Region A and Region B stayed above 4% for a third year. "
                "Higher rates raise the cost of new track, new wagons and new branches, and "
                "they change what a deposit costs a bank. This note looks at both effects."
            ),
            H("Railways"),
            P(
                "Sample Rail Co. (ZZRL) pays an average rate of 4.6% on its debt of $5.2 "
                "billion, and 20% of that debt comes due before the end of 2026. A rise of 1 "
                "percentage point in the rate on new debt lowers its 2027 net income by about "
                "$8 million."
            ),
            H("Banks"),
            P(
                "Sample Bank Co. (ZZBK) paid 2.9% on its deposits in the second quarter of "
                "2025, against 2.1% a year earlier. Its net interest margin fell to 2.35% in "
                "the same period."
            ),
            Break(),
            H("Outlook for freight"),
            *freight_outlook(),
            Break(),
            *disclosures(
                1,
                "Analyst A certifies that the views in this document are the analyst's own.",
                "The publisher received no fee from Sample Rail Co. in the last 12 months.",
                "The publisher acted as an adviser to Sample Bank Co. in the last 12 months.",
            ),
            *LEGAL,
        ),
    ),
    Report(
        document_id="RPT000601",
        title="Region A: growth slows and inflation eases",
        doc_kind="Economics note",
        research_area="economics",
        published_at="2025-09-18T07:00:00Z",
        analyst_key="an_02",
        region="Region A",
        body=(
            H("Growth"),
            P(
                "The economy of Region A grew 1.6% on a year earlier in the second quarter of "
                "2025, after 2.1% in the first quarter. Household spending slowed, and "
                "exports of grain and metals rose."
            ),
            H("Inflation"),
            P(
                "Consumer prices rose 2.9% on a year earlier in August 2025, the lowest rate "
                "since 2021. Prices of services still rose 3.8%."
            ),
            H("Policy rate"),
            P(
                "The central bank of Region A holds its policy rate at 4.25%. We expect the "
                "policy rate in a range of 3.50 - 3.75% at the end of 2026, after three cuts "
                "of 25bp each."
            ),
            H("Forecasts"),
            T(
                "Table 1: Forecasts for Region A (% change on a year earlier, unless stated)",
                (
                    ("", "2025", "2025", "2026", "2026"),
                    ("", "First half", "Second half", "First half", "Second half"),
                    ("Indicator", "Actual", "Forecast", "Forecast", "Forecast"),
                    ("GDP growth", "1.9", "1.5", "1.4", "1.8"),
                    ("Consumer price inflation", "3.2", "2.8", "2.5", "2.2"),
                    ("Unemployment rate (%)", "4.6", "4.9", "5.1", "5.0"),
                    ("Policy rate", "4.25", "4.00", "3.75", "3.50"),
                ),
                header_rows=3,
            ),
        ),
    ),
    Report(
        document_id="RPT000602",
        title="Rates: we expect a cut of 25bp",
        doc_kind="Rates note",
        research_area="ficc",
        published_at="2025-09-26T07:00:00Z",
        analyst_key="an_02",
        region="Region A",
        body=(
            H("The decision"),
            P(
                "We expect the central bank of Region A to cut its policy rate by 25bp to "
                "4.00% on 2025-10-08. Inflation fell to 2.9% in August 2025, and growth slowed "
                "to 1.6% in the second quarter."
            ),
            H("Yields"),
            P(
                "The 2-year yield of Region A fell 12bp to 3.85% this week, and the 10-year "
                "yield fell 5bp to 4.30%. The gap between the two widened to 45bp."
            ),
            H("Recommendation"),
            P(
                f"Our recommendation is to {rating(1).lower()} 5-year government bonds of "
                f"Region A and to {rating(3).lower()} 2-year notes against them. Our target "
                "for the 5-year yield is 3.90% at the end of 2025, from 4.05% today."
            ),
            H("Credit"),
            P(
                "Sample Rail Co. (ZZRL) sold a 10-year bond on 2025-09-23 at a spread of 145bp "
                "over government bonds. The spread of the sector average was 160bp on the "
                "same day."
            ),
            H("Forecasts by region"),
            Side(
                T(
                    "Table 1: Yield forecasts for Region A (%)",
                    (
                        ("Maturity", "End 2025", "End 2026"),
                        ("2-year", "3.70", "3.40"),
                        ("5-year", "3.90", "3.70"),
                        ("10-year", "4.25", "4.10"),
                    ),
                ),
                T(
                    "Table 2: Yield forecasts for Region B (%)",
                    (
                        ("Maturity", "End 2025", "End 2026"),
                        ("2-year", "4.40", "4.00"),
                        ("5-year", "4.55", "4.30"),
                        ("10-year", "4.80", "4.60"),
                    ),
                ),
            ),
        ),
    ),
]
