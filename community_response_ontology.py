"""dlt filesystem pipeline: load ontology.ison of community_response into Snowflake.

Tables in dataset community_response: ontology_entities, ontology_relationships, ontology_gaps.
Each run replaces them with the current file.
"""

from typing import Iterator

import dlt
from dlt.sources import TDataItems
from dlt.sources.filesystem import FileItemDict, filesystem

from gate import ONTOLOGY_DIR, parse_ison


def _entity(ref: str) -> str:
    return ref.removeprefix(":Entity:")  # joins to ontology_entities.id


@dlt.transformer
def read_ison(items: Iterator[FileItemDict]) -> Iterator[TDataItems]:
    for file_obj in items:
        with file_obj.open(mode="r", encoding="utf-8") as f:
            sections = parse_ison(f.read())
        yield dlt.mark.with_table_name(
            [{**r, "inferred": r["inferred"] == "true"} for r in sections["nodes.Entity"]],
            "ontology_entities",
        )
        yield dlt.mark.with_table_name(
            [
                {
                    "relationship": name.removeprefix("edges."),
                    "from_entity": _entity(r["from"]),  # from/to are reserved words in Snowflake
                    "to_entity": _entity(r["to"]),
                    "via": r["via"],
                    "inferred": r["inferred"] == "true",
                }
                for name, rows in sections.items() if name.startswith("edges.")
                for r in rows
            ],
            "ontology_relationships",
        )
        yield dlt.mark.with_table_name(
            [{**r, "concept": _entity(r["concept"])} for r in sections["nodes.SemanticGap"]],
            "ontology_gaps",
        )


def load_ontology() -> None:
    pipeline = dlt.pipeline(
        pipeline_name="community_response_ontology",
        destination="snowflake",
        dataset_name="community_response",
    )
    files = filesystem(bucket_url=ONTOLOGY_DIR.resolve().as_uri(), file_glob="ontology.ison")
    load_info = pipeline.run(files | read_ison(), write_disposition="replace")
    print(load_info)  # noqa: T201
    print(pipeline.last_trace.last_normalize_info)  # noqa: T201


if __name__ == "__main__":
    load_ontology()
