"""Every quotation in the article exists in the saved page or source window."""
from __future__ import annotations

import probe06


def test_docs_and_source_quotes_verify():
    quotes, missing_docs = probe06.verify_docs()
    source_quotes, missing_source = probe06.verify_sources()
    assert missing_docs == []
    assert missing_source == []
    assert len(quotes) == 17 and len(source_quotes) == 15
    assert all(record["verified"] for record in quotes + source_quotes)


def test_source_quotes_are_inside_their_declared_line_range():
    for record in probe06.SOURCE_QUOTES:
        lines = (probe06.SOURCES / record["file"]).read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        assert window, record["key"]
        assert record["must"].lower() in "\n".join(window).lower(), record["key"]


def test_is_data_mapping_definition_is_quoted_from_vma_h(tmp_path):
    keys = {record["key"]: record for record in probe06.SOURCE_QUOTES}
    record = keys["src_kernel_is_data_mapping"]
    assert record["file"] == "src/mm_vma.h"
    lines = (probe06.SOURCES / record["file"]).read_text(encoding="utf-8").splitlines()
    window = lines[record["start"] - 1:record["end"]]
    assert "static inline bool is_data_mapping(vm_flags_t flags)" in window
    assert "VM_SHARED" in record["must"]


def test_vm_enough_memory_quotes_all_three_modes():
    keys = {record["key"]: record for record in probe06.SOURCE_QUOTES}
    record = keys["src_kernel_vm_enough_memory"]
    assert record["file"] == "src/mm_util.c"
    lines = (probe06.SOURCES / record["file"]).read_text(encoding="utf-8").splitlines()
    window = "\n".join(lines[record["start"] - 1:record["end"]])
    assert "int __vm_enough_memory(struct mm_struct *mm, long pages, int cap_sys_admin)" \
        in window
    assert "sysctl_overcommit_memory == OVERCOMMIT_ALWAYS" in window
    assert "pages > totalram_pages() + total_swap_pages" in window
    assert "allowed = vm_commit_limit();" in window
    assert "percpu_counter_read_positive(&vm_committed_as) < allowed" in window


def test_doc_quotes_come_from_saved_files():
    for record in probe06.DOC_QUOTES:
        path = probe06.SOURCES / record["file"]
        assert path.exists(), record["file"]
        assert probe06.norm(record["must"]) in probe06.norm(
            path.read_text(encoding="utf-8")), record["key"]
