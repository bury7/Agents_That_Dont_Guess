import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    import data_chat

    return data_chat, mo


@app.cell
def _(mo):
    mo.md("""
    # Ask my data

    Questions about how the dlt maintainers respond to community contributors. Each question is planned by the
    model, checked by a fixed gate (read-only SELECT on the CDM tables, known metrics, LIMIT at most 200), run
    read-only on Snowflake, and answered from the rows. Later questions are follow-ups of the earlier ones;
    reload the page to start over.
    """)


@app.cell
def _(mo):
    get_turns, set_turns = mo.state([])
    return get_turns, set_turns


@app.cell
def _(mo):
    form = (
        mo.md("{question}\n\n{semantics}")
        .batch(
            question=mo.ui.text_area(placeholder="How many community pull requests wait for a maintainer?", full_width=True),
            semantics=mo.ui.switch(value=True, label="Use the semantic view and the ontology"),
        )
        .form(submit_button_label="Ask")
    )
    form
    return (form,)


@app.cell
def _(data_chat, form, get_turns, mo, set_turns):
    mo.stop(form.value is None or not form.value["question"].strip())
    with mo.status.spinner("Planning, checking, running, answering..."):
        # marimo already runs an event loop; pydantic-ai's run_sync needs a thread without one
        from concurrent.futures import ThreadPoolExecutor as _Pool

        with _Pool(max_workers=1) as _pool:
            _turn = _pool.submit(
                data_chat.ask, form.value["question"].strip(), get_turns(), semantics=form.value["semantics"]
            ).result()
    set_turns(get_turns() + [_turn])


@app.cell
def _(get_turns, mo):
    def show(turn):
        parts = [mo.md(f"### {turn['question']}\n`{turn['status']}`\n\n{turn['answer'] or ''}")]
        if turn["rows"]:
            parts.append(mo.ui.table(turn["rows"], selection=None))
        if turn["sql"]:
            import sqlglot as _sqlglot

            _pretty = _sqlglot.transpile(turn["sql"], read="snowflake", write="snowflake", pretty=True)[0]
            parts.append(mo.md(f"**SQL that passed the gate** (run read-only as READER)\n```sql\n{_pretty}\n```"))
        return mo.vstack(parts)

    mo.vstack([show(t) for t in reversed(get_turns())]) if get_turns() else mo.md("_No questions yet._")


if __name__ == "__main__":
    app.run()
