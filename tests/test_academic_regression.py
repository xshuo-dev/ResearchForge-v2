"""P7-16: run the academic paths again on this machine and keep the artefacts.

Each case drives the real thesis service inside a real sidecar store: chapters in,
numbering checked, an export written to disk, sizes and hashes recorded. Nothing here
fabricates a paper; it exercises the toolchain a paper would go through.
"""

from __future__ import annotations

import pathlib

import pytest

from runtime.sidecar.store import Store
from runtime.thesis.service import ThesisService, ThesisServiceError

DEGREES = ("undergraduate", "postgraduate")

BODY = """## 1 引言

注意力机制改变了序列建模的方式。如图 1 所示，训练损失随步数下降。

## 2 方法

我们在 d 维空间上定义缩放点积注意力。

## 3 实验

批大小为 32，学习率 1e-3，共训练 12 轮。

## 4 结论

结果与理论预期一致，但仍需更大规模验证。
"""


@pytest.fixture()
def project(scratch):
    store = Store(pathlib.Path(scratch) / "state")
    root = pathlib.Path(scratch) / "workspaces" / "academic"
    root.mkdir(parents=True, exist_ok=True)
    created = store.add_project("学术回归", str(root))
    return store, created["project_id"] if isinstance(created, dict) else created


def test_a_degree_profile_creates_chapters_and_exports_a_docx(scratch, project):
    store, project_id = project
    service = ThesisService(store)
    sizes = {}
    for degree in DEGREES:
        work = service.create(project_id, f"注意力小样本实验 · {degree}", degree=degree)
        chapters = work["chapters"]
        assert len(chapters) >= 6, degree
        for chapter in chapters[:3]:
            service.update_chapter(project_id, chapter["chapterId"], BODY)
        exported = service.export(project_id, stem=f"thesis-{degree}")
        target = pathlib.Path(exported["path"])
        assert target.is_file(), exported
        assert target.stat().st_size > 5_000, (degree, exported)
        assert exported.get("sha256OnDisk")
        sizes[degree] = target.stat().st_size
    assert len(set(sizes.values())) == len(sizes), "the two degree profiles must differ on disk"


def test_the_undergraduate_profile_starts_from_the_template_chapters(project):
    store, project_id = project
    service = ThesisService(store)
    work = service.create(project_id, "模板检查", degree="undergraduate")
    titles = [chapter["title"] for chapter in work["chapters"]]
    assert len(titles) >= 6
    assert all(title.strip() for title in titles), titles


def test_a_broken_cross_reference_is_reported(scratch, project):
    from runtime.thesis import numbering

    store, project_id = project
    service = ThesisService(store)
    work = service.create(project_id, "编号检查", degree="undergraduate")
    chapter = work["chapters"][2]
    service.update_chapter(project_id, chapter["chapterId"], BODY + "\n\n如图 9 所示，误差继续下降。\n")
    profile = service._profile(store.get_thesis_project(project_id))
    report = numbering.collect(profile)
    assert report.problems, "a reference to figure 9 with no such caption must be a problem"
    assert any(problem.kind == "figure" and "9" in str(problem.target) for problem in report.problems), [
        (p.kind, p.target, p.reason) for p in report.problems
    ]


def test_an_export_of_an_unknown_project_is_refused(scratch):
    store = Store(pathlib.Path(scratch) / "state")
    service = ThesisService(store)
    with pytest.raises(ThesisServiceError):
        service.export("prj_missing", stem="nope")


def test_saving_a_chapter_that_does_not_exist_is_refused(scratch, project):
    store, project_id = project
    service = ThesisService(store)
    service.create(project_id, "章节检查", degree="undergraduate")
    with pytest.raises((ThesisServiceError, KeyError, ValueError)):
        service.update_chapter(project_id, "ch_missing", BODY)
