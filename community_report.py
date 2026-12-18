import marimo

__generated_with = "0.14.5"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import altair as alt
    import dlt
    return alt, dlt, mo


@app.cell
def _(dlt):
    # read-only: on dltHub the app has only read access, through the named destination "reader"
    dataset = dlt.dataset(dlt.destinations.snowflake(destination_name="reader"), "community_response")
    return (dataset,)


@app.cell
def _(mo):
    mo.md(
        """
        # Who waits for the dlt maintainers?

        Pull requests, issues, comments and reviews of dlt-hub/dlt since 2025-07-01. Maintainers, community and bots
        follow the rules we agreed in the ontology. Months are UTC. The sections run from the long history to the
        waiting now.
        """
    )
    return


@app.cell
def _(dataset):
    # metrics of ontology.ison (nodes.Metric), as written
    df_chart0 = dataset("""
        SELECT
          (SELECT MEDIAN(f.hours_to_first_response) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
             WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at) AS first_time_median_hours,
          (SELECT COUNT(f.hours_to_first_response) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
             WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at) AS first_time_answered,
          (SELECT COUNT(*) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
             WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at AND f.is_response_measurable
               AND f.first_response_at IS NULL AND NOT f.is_withdrawn) AS first_time_unanswered,
          (SELECT COUNT(*) FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
             WHERE p.role = 'community' AND f.created_at = p.first_pull_request_at AND f.is_response_measurable
               AND f.is_withdrawn) AS first_time_withdrawn,
          (SELECT COUNT(*) FROM fact_pull_request WHERE is_waiting_for_maintainer) AS waiting_now,
          (SELECT COUNT(*) FROM dim_person WHERE role = 'community'
             AND first_pull_request_at >= DATE_TRUNC('month', CURRENT_TIMESTAMP())) AS new_contributors_mtd,
          (SELECT SUM(CASE WHEN p.role = 'community' THEN 1 ELSE 0 END)
                  / NULLIF(SUM(CASE WHEN p.role IN ('community', 'maintainer') THEN 1 ELSE 0 END), 0)
             FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk WHERE f.is_merged) AS community_merged_share
    """).df()
    return (df_chart0,)


@app.cell
def _(df_chart0, mo):
    _t = df_chart0.iloc[0]
    mo.hstack(
        [
            mo.stat(
                value=f"{float(_t.first_time_median_hours):.1f} h",
                label="Median wait for a first response, first-time contributors",
                caption=f"{int(_t.first_time_answered)} answered, {int(_t.first_time_unanswered)} still unanswered, "
                f"{int(_t.first_time_withdrawn)} withdrawn",
                bordered=True,
            ),
            mo.stat(
                value=str(int(_t.waiting_now)),
                label="Community pull requests waiting for a maintainer now",
                bordered=True,
            ),
            mo.stat(
                value=str(int(_t.new_contributors_mtd)),
                label="New contributors this month",
                caption="month to date, UTC",
                bordered=True,
            ),
            mo.stat(
                value=f"{float(_t.community_merged_share):.1%}",
                label="Community share of merged pull requests",
                caption="bots left out of both parts",
                bordered=True,
            ),
        ],
        widths="equal",
    )
    return


@app.cell
def _(mo):
    mo.md(
        """
        ## 1. Who is a maintainer?

        Maintainers under our rule: GitHub label OWNER, MEMBER or COLLABORATOR, or at least 10 pull requests of others
        reviewed, or a pull request of another author merged or closed. Each person counts once, with the highest
        `author_association` label on any of their rows.
        """
    )
    return


@app.cell
def _(dataset):
    df_chart1 = dataset("""
        SELECT * FROM (
          SELECT label, role, COUNT(*) AS people,
                 CASE label WHEN 'OWNER' THEN 1 WHEN 'MEMBER' THEN 2 WHEN 'COLLABORATOR' THEN 3 WHEN 'CONTRIBUTOR' THEN 4 ELSE 5 END AS n
          FROM (
            SELECT p.person_sk, p.role,
                   CASE MIN(CASE a.author_association WHEN 'OWNER' THEN 1 WHEN 'MEMBER' THEN 2 WHEN 'COLLABORATOR' THEN 3
                                                      WHEN 'CONTRIBUTOR' THEN 4 ELSE 5 END)
                        WHEN 1 THEN 'OWNER' WHEN 2 THEN 'MEMBER' WHEN 3 THEN 'COLLABORATOR' WHEN 4 THEN 'CONTRIBUTOR' ELSE 'NONE' END AS label
            FROM (
              SELECT author_person_sk AS person_sk, author_association FROM fact_pull_request
              UNION ALL SELECT author_person_sk, author_association FROM fact_issue
              UNION ALL SELECT person_sk, author_association FROM fact_conversation_activity
            ) AS a
            JOIN dim_person AS p ON p.person_sk = a.person_sk
            WHERE p.role IN ('maintainer', 'community')
            GROUP BY p.person_sk, p.role
          ) AS per_person
          GROUP BY label, role
        ) ORDER BY n, role
    """).df()
    return (df_chart1,)


@app.cell
def _(alt, df_chart1):
    _m = df_chart1[df_chart1.role == "maintainer"]
    _total = int(_m.people.sum())
    _contributor = int(_m[_m.label == "CONTRIBUTOR"].people.sum())
    _base = alt.Chart(_m).encode(
        y=alt.Y("label:N", sort="-x", title=None),
        x=alt.X("people:Q", title="Maintainers"),
    )
    # number inside the bar end: never clipped at the right edge of a full-width chart
    _chart = (
        _base.mark_bar()
        + _base.mark_text(align="right", dx=-8, fontSize=18, fontWeight="bold", color="white").encode(text="people:Q")
    ).properties(
        title=alt.TitleParams(
            f"Our {_total} maintainers, by GitHub label",
            subtitle=f"GitHub's labels show {_total - _contributor} maintainers; {_contributor} more do maintainer work "
            "but are labelled CONTRIBUTOR (private org membership).",
            anchor="start",
            fontSize=16,
            subtitleFontSize=14,
        ),
        width="container",
        height=220,
    ).configure_axis(labelFontSize=16, titleFontSize=16)
    _chart
    return


@app.cell
def _(df_chart1, mo):
    _order = ["OWNER", "MEMBER", "COLLABORATOR", "CONTRIBUTOR", "NONE"]
    _p = df_chart1.pivot_table(index="label", columns="role", values="people", aggfunc="sum", fill_value=0)
    _p = _p.reindex(index=_order, columns=["maintainer", "community"], fill_value=0)
    _rows = [f"| {_l} | {int(_r.maintainer)} | {int(_r.community)} |" for _l, _r in _p.iterrows()]
    mo.md(
        "People per GitHub label and role, each person once with their highest label:\n\n"
        "| label | maintainer | community |\n|---|---:|---:|\n"
        + "\n".join(_rows)
        + f"\n| **total** | **{int(_p.maintainer.sum())}** | **{int(_p.community.sum())}** |"
    )
    return


@app.cell
def _(mo):
    mo.md(
        """
        ## 2. First response over time

        Median hours from opening to the first maintainer comment or review, per month opened. Community pull requests
        that are measurable (created on or after 2025-07-01, not a draft now) and got a response. First-time = the
        author's first pull request in the data. Few pull requests per month: see `answered_prs` in the tooltip.
        """
    )
    return


@app.cell
def _(dataset):
    df_chart2 = dataset("""
        SELECT * FROM (
          SELECT DATE_TRUNC('month', f.created_at) AS month,
                 CASE WHEN f.created_at = p.first_pull_request_at THEN 'first-time' ELSE 'returning' END AS contributor,
                 MEDIAN(f.hours_to_first_response) AS median_hours,
                 COUNT(f.hours_to_first_response) AS answered_prs
          FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
          WHERE p.role = 'community' AND f.hours_to_first_response IS NOT NULL
          GROUP BY 1, 2
        ) ORDER BY month, contributor
    """).df()
    return (df_chart2,)


@app.cell
def _(alt, df_chart2):
    _chart = alt.Chart(df_chart2).mark_line(point=True).encode(
        x=alt.X("month:T", title="Month opened"),
        y=alt.Y("median_hours:Q", title="Median hours to first response (log)", scale=alt.Scale(type="log")),
        color=alt.Color("contributor:N", title="Contributor"),
        tooltip=["month:T", "contributor:N", alt.Tooltip("median_hours:Q", format=".1f"), "answered_prs:Q"],
    ).properties(title="Median hours to first response, first-time vs returning community contributors", width=640)
    _chart
    return


@app.cell
def _(mo):
    mo.md("## 3. Community share of merged pull requests")
    return


@app.cell
def _(dataset):
    df_chart3 = dataset("""
        SELECT * FROM (
          SELECT DATE_TRUNC('month', f.merged_at) AS month,
                 SUM(CASE WHEN p.role = 'community' THEN 1 ELSE 0 END) AS community_merged,
                 SUM(CASE WHEN p.role IN ('community', 'maintainer') THEN 1 ELSE 0 END) AS non_bot_merged,
                 SUM(CASE WHEN p.role = 'community' THEN 1 ELSE 0 END)
                   / NULLIF(SUM(CASE WHEN p.role IN ('community', 'maintainer') THEN 1 ELSE 0 END), 0) AS community_share
          FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
          WHERE f.is_merged AND f.merged_at >= '2025-07-01'
          GROUP BY 1
        ) ORDER BY month
    """).df()
    df_chart3["community_share"] = df_chart3["community_share"].astype(float)
    return (df_chart3,)


@app.cell
def _(alt, df_chart3):
    _chart = alt.Chart(df_chart3).mark_line(point=True).encode(
        x=alt.X("month:T", title="Month merged"),
        y=alt.Y("community_share:Q", title="Community share", axis=alt.Axis(format="%")),
        tooltip=["month:T", alt.Tooltip("community_share:Q", format=".1%"), "community_merged:Q", "non_bot_merged:Q"],
    ).properties(title="Community share of merged pull requests (bots excluded)", width=640)
    _chart
    return


@app.cell
def _(mo):
    mo.md(
        """
        ## 4. New contributors per month

        Community persons dated by their first pull request in the data. History starts 2025-07-01, so months before
        2025-10 overcount (grey): a first pull request in the data is not always the first one ever.
        """
    )
    return


@app.cell
def _(dataset):
    df_chart4 = dataset("""
        SELECT * FROM (
          SELECT DATE_TRUNC('month', first_pull_request_at) AS month, COUNT(*) AS new_contributors,
                 CASE WHEN DATE_TRUNC('month', first_pull_request_at) < '2025-10-01' THEN 'unreliable (overcounts)' ELSE 'reliable' END AS reliability
          FROM dim_person
          WHERE role = 'community' AND first_pull_request_at >= '2025-07-01'
          GROUP BY 1
        ) ORDER BY month
    """).df()
    return (df_chart4,)


@app.cell
def _(alt, df_chart4):
    _chart = alt.Chart(df_chart4).mark_bar().encode(
        x=alt.X("yearmonth(month):O", title="Month of first pull request"),
        y=alt.Y("new_contributors:Q", title="New contributors"),
        color=alt.Color(
            "reliability:N",
            scale=alt.Scale(domain=["reliable", "unreliable (overcounts)"], range=["#4c78a8", "#c7c7c7"]),
            title="",
        ),
        tooltip=["month:T", "new_contributors:Q", "reliability:N"],
    ).properties(title="New contributors per month", width=640)
    _chart
    return


@app.cell
def _(mo):
    mo.md(
        """
        ## 5. Backlog

        Non-bot pull requests opened and closed per month. Net flow = opened - closed: above 0, the open backlog grows.
        Drafts count, because the draft status of the past is not loaded.
        """
    )
    return


@app.cell
def _(dataset):
    df_chart5 = dataset("""
        SELECT * FROM (
          SELECT COALESCE(o.month, c.month) AS month, COALESCE(o.opened, 0) AS opened, COALESCE(c.closed, 0) AS closed,
                 COALESCE(o.opened, 0) - COALESCE(c.closed, 0) AS net_flow
          FROM (
            SELECT DATE_TRUNC('month', f.created_at) AS month, COUNT(*) AS opened
            FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
            WHERE p.role IN ('community', 'maintainer') AND f.created_at >= '2025-07-01' GROUP BY 1
          ) AS o
          FULL OUTER JOIN (
            SELECT DATE_TRUNC('month', f.closed_at) AS month, COUNT(*) AS closed
            FROM fact_pull_request f JOIN dim_person p ON p.person_sk = f.author_person_sk
            WHERE p.role IN ('community', 'maintainer') AND f.closed_at >= '2025-07-01' GROUP BY 1
          ) AS c ON c.month = o.month
        ) ORDER BY month
    """).df()
    df_chart5["net_flow"] = df_chart5["net_flow"].astype(int)  # Snowflake NUMBER arrives as Decimal; altair needs int
    return (df_chart5,)


@app.cell
def _(alt, df_chart5):
    _base = alt.Chart(df_chart5).encode(x=alt.X("yearmonth(month):O", title="Month"))
    _bars = _base.transform_fold(["opened", "closed"], as_=["flow", "prs"]).mark_bar().encode(
        xOffset="flow:N",
        y=alt.Y("prs:Q", title="Pull requests"),
        color=alt.Color("flow:N", title=""),
        tooltip=["month:T", "flow:N", "prs:Q"],
    )
    _net = _base.mark_line(point=True, color="black").encode(
        y=alt.Y("net_flow:Q", title="Net flow (opened - closed)"),
        tooltip=["month:T", "net_flow:Q"],
    )
    _chart = alt.layer(_bars, _net).resolve_scale(y="independent").properties(
        title="Non-bot pull requests opened and closed per month, net flow as the line", width=640
    )
    _chart
    return


@app.cell
def _(mo):
    mo.md(
        """
        ## 6. Waiting now

        Community pull requests waiting for a maintainer: open, not a draft, and no maintainer comment or review after
        the author's latest comment or review (or after opening). Hours are counted from `waiting_since` now.
        """
    )
    return


@app.cell
def _(dataset):
    df_chart6 = dataset("""
        SELECT * FROM (
          SELECT CASE WHEN h < 168 THEN 'under 1 week' WHEN h < 672 THEN '1-4 weeks'
                      WHEN h < 2160 THEN '1-3 months' ELSE 'over 3 months' END AS waiting_for,
                 CASE WHEN h < 168 THEN 1 WHEN h < 672 THEN 2 WHEN h < 2160 THEN 3 ELSE 4 END AS n,
                 COUNT(*) AS waiting_prs
          FROM (
            SELECT DATEDIFF('second', waiting_since, CURRENT_TIMESTAMP()) / 3600.0 AS h
            FROM fact_pull_request WHERE is_waiting_for_maintainer
          ) AS w
          GROUP BY 1, 2
        ) ORDER BY n
    """).df()
    return (df_chart6,)


@app.cell
def _(alt, df_chart6):
    _chart = alt.Chart(df_chart6).mark_bar().encode(
        x=alt.X("waiting_for:N", sort=["under 1 week", "1-4 weeks", "1-3 months", "over 3 months"], title="Waiting for"),
        y=alt.Y("waiting_prs:Q", title="Pull requests"),
        tooltip=["waiting_for:N", "waiting_prs:Q"],
    ).properties(title="Community pull requests waiting for a maintainer now", width=480)
    _chart
    return


@app.cell
def _(mo):
    mo.md(
        """
        ## Data Gaps

        From the ontology (`.dlthub/ontology/community_response/ontology.ison`), not charted:

        1. History starts 2025-07-01: new contributors per month are reliable only from 2025-10 on; earlier months overcount.
        2. Comments are loaded from `updated_at` 2025-07-01 on: issues and pull requests created before 2025-07-01 can miss
           earlier comments, so first response is measured only for items created on or after 2025-07-01.
        3. The time a draft pull request became ready for review is not loaded: the wait counts from `created_at`, and a
           pull request opened as a draft looks like it waited longer. Drafts now are left out of first-response and waiting.
        4. Commits are not loaded: an author who pushes fixes without commenting looks like they are not waiting.
        5. A merge or a close by a maintainer without a comment or review is not counted as a response: `merged_by` is not
           loaded.
        """
    )
    return


if __name__ == "__main__":
    app.run()
