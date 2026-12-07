"""F4 server-side book assembly.

Builds the whole-book compile payload for a trust project from the server's own
data: the project TOC, the latest version of each topic, the project's sources, and
the rights line. Used when a caller asks for `assemble=true`, so the compiled book
never depends on the client's copy of the content.

Mirrors the mobile `topicsToBook` / `makeLesson` / `rightsMetadata`
(mobile/src/lib/artifactToBook.ts, mobile/app/trust/[projectId].tsx). Keep the output
shape in step with them. Pure over the repo reads; no writes.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from . import project_repo, topic_repo
from .publish_gate import latest_by_topic


def _topic(topic_id: str, title: str | None) -> dict:
    return {"id": topic_id, "title": title, "subtopics": [], "prerequisites": []}


def _lesson(title: str, sections: list[dict]) -> dict:
    out = []
    for s in sections:
        section = {"heading": s.get("heading"), "body_markdown": s.get("body")}
        if s.get("source_ids") is not None:
            section["source_ids"] = s.get("source_ids")
        out.append(section)
    return {
        "topic": title,
        "level": "",
        "language": "en",
        "synopsis": "",
        "learning_objectives": [],
        "sections": out,
        "key_takeaways": [],
        "further_reading": [],
    }


def _rights_metadata(project) -> dict | None:
    if not project.rights_attested_at or not project.rights_holder:
        return None
    year = project.rights_attested_at.astimezone(UTC).year
    return {"rights": f"© {year} {project.rights_holder}. All rights reserved."}


async def assemble_project_book(conn, *, project_id) -> dict | None:
    """The assembled book for a project, or None if the project does not exist."""
    project = await project_repo.get_project(conn, project_id=project_id)
    if project is None:
        return None
    inputs = await project_repo.list_inputs(conn, project_id=project_id)
    latest = latest_by_topic(await topic_repo.list_topic_versions(conn, project_id=project_id))

    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    toc = project.toc or {"subjects": []}
    subjects: list[dict] = []
    content: dict[str, dict] = {}
    all_sections: list[dict] = []

    for subject in toc.get("subjects") or []:
        units: list[dict] = []
        for unit in subject.get("units") or []:
            unit_id = unit.get("id")
            title = unit.get("title")
            units.append(_topic(unit_id, title))
            version = latest.get(unit_id)
            secs = list(((version.content or {}).get("sections") or []) if version else [])
            all_sections.extend(secs)
            content[unit_id] = {
                "topicId": unit_id,
                "title": title,
                "lesson": _lesson(title, secs),
                "generatedAt": now,
            }
        subjects.append({"subject_label": subject.get("subject_label"), "units": units})

    # Sources: one list across all topics, labelled S1..Sn in input order.
    labels = {inp.id: f"S{i + 1}" for i, inp in enumerate(inputs)}
    by_id = {inp.id: inp for inp in inputs}
    cited = list(dict.fromkeys(sid for s in all_sections for sid in (s.get("source_ids") or [])))
    if cited:
        lines = []
        for sid in cited:
            inp = by_id.get(sid)
            name = (inp.title or inp.source_ref or (inp.content or "")[:80]) if inp else "(source)"
            lines.append(f"- [{labels.get(sid, 'cited')}] {name}")
        sources_id = str(uuid.uuid4())
        subjects.append({"subject_label": "Sources", "units": [_topic(sources_id, "Sources")]})
        content[sources_id] = {
            "topicId": sources_id,
            "title": "Sources",
            "lesson": _lesson("Sources", [{"heading": "Sources", "body": "\n".join(lines)}]),
            "generatedAt": now,
        }

    book = {
        "id": str(uuid.uuid4()),
        "title": (project.title or "").strip() or "Untitled",
        "toc": {"subjects": subjects},
        "content": content,
        "createdAt": now,
        "updatedAt": now,
    }
    meta = _rights_metadata(project)
    if meta is not None:
        book["metadata"] = meta
    return book
