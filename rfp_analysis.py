# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License.

"""Analyze RFP documents with Azure Content Understanding and parse the result."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from azure.ai.contentunderstanding.aio import ContentUnderstandingClient

LAYOUT_ANALYZER_ID = "prebuilt-layout"
UNKNOWN_CUSTOMER = "Unknown customer"

_SME_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("artificial intelligence", "azure ai", "machine learning", "copilot", "semantic search"), "AI Specialist"),
    (("data", "analytics", "lakehouse", "business intelligence"), "Data Platform Engineer"),
    (("identity", "security", "compliance", "zero trust"), "Security Architect"),
    (("integration", "automation", "event-driven", "api"), "Integration Architect"),
    (("observability", "operations", "monitoring", "reliability"), "Cloud Operations Specialist"),
    (("application", "app modernization", "serverless"), "Application Architect"),
)

_CUSTOMER_LINE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:customer|client|organization)\s*[:\-]\s*(?P<value>.*?)\s*$",
    re.IGNORECASE,
)
_FIELD_LINE = re.compile(r"^\s*(?:#{1,6}\s*)?[A-Za-z][A-Za-z0-9 &/()_-]*\s*:\s*.*$")
_MAJOR_SECTION = re.compile(r"^\s*(?:#{1,6}\s*)?(?P<number>\d+)\.\s+(?P<value>.+?)\s*$")
_CAPABILITY_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?\d+\.\d+(?:\.\d+)?[.)]?\s+(?P<value>[^:]+?)\s*:?\s*$"
)
_HTML_TABLE_ROW = re.compile(
    r"<tr\b[^>]*>\s*<t[dh]\b[^>]*>(?P<label>.*?)</t[dh]>\s*<t[dh]\b[^>]*>(?P<value>.*?)</t[dh]>\s*</tr>",
    re.IGNORECASE | re.DOTALL,
)
_HTML_TABLE_TAG = re.compile(r"</?(?:table|thead|tbody|tfoot|tr|td|th)\b[^>]*>", re.IGNORECASE)
_HTML_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class RfpAnalysis:
    """Customer, required capabilities, and recommended SMEs extracted from an RFP."""

    customer: str = UNKNOWN_CUSTOMER
    required_capabilities: list[str] = field(default_factory=list)
    recommended_smes: list[str] = field(default_factory=list)


class RfpDocumentAnalyzer:
    """Runs the Content Understanding ``prebuilt-layout`` analyzer and parses its markdown."""

    def __init__(self, client: ContentUnderstandingClient) -> None:
        self._client = client

    async def analyze(self, document: bytes) -> RfpAnalysis:
        if document is None:
            raise ValueError("document is required.")

        poller = await self._client.begin_analyze_binary(
            analyzer_id=LAYOUT_ANALYZER_ID,
            binary_input=document,
        )
        result = await poller.result()

        contents = result.contents or []
        markdown = contents[0].markdown if contents else None
        return parse_rfp_analysis(markdown)


def parse_rfp_analysis(content: str | None) -> RfpAnalysis:
    """Parse Content Understanding markdown into an :class:`RfpAnalysis`."""
    if content is None or not content.strip():
        return RfpAnalysis()

    lines = [line.strip() for line in _normalize_content(content).replace("\r\n", "\n").split("\n")]

    capabilities = _extract_capabilities(lines)
    return RfpAnalysis(
        customer=_extract_customer(lines),
        required_capabilities=capabilities,
        recommended_smes=_recommend_smes(capabilities),
    )


def _extract_customer(lines: list[str]) -> str:
    for index, line in enumerate(lines):
        match = _CUSTOMER_LINE.match(line)
        if not match:
            continue

        value = _clean_value(match.group("value"))
        if value:
            return value

        for next_line in lines[index + 1:]:
            if _is_field_or_section_boundary(next_line):
                break
            value = _clean_value(next_line)
            if value:
                return value

    return UNKNOWN_CUSTOMER


def _extract_capabilities(lines: list[str]) -> list[str]:
    section_start = -1
    section_number = -1

    for index, line in enumerate(lines):
        heading = _MAJOR_SECTION.match(line)
        if heading and "required capabilities" in heading.group("value").lower():
            section_start = index
            section_number = int(heading.group("number"))
            break

    if section_start < 0:
        return []

    capabilities: list[str] = []
    seen: set[str] = set()
    for line in lines[section_start + 1:]:
        major_section = _MAJOR_SECTION.match(line)
        if major_section and int(major_section.group("number")) > section_number:
            break

        capability = _CAPABILITY_HEADING.match(line)
        if capability:
            name = _clean_value(capability.group("value"))
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                capabilities.append(name)

    return capabilities


def _recommend_smes(capabilities: list[str]) -> list[str]:
    searchable = " ".join(capabilities).lower()
    return [
        sme
        for keywords, sme in _SME_RULES
        if any(keyword in searchable for keyword in keywords)
    ]


def _is_field_or_section_boundary(line: str) -> bool:
    return bool(
        _CUSTOMER_LINE.match(line)
        or _MAJOR_SECTION.match(line)
        or _FIELD_LINE.match(line)
    )


def _clean_value(value: str) -> str:
    return value.strip().strip("#*_-:").strip()


def _normalize_content(content: str) -> str:
    def replace_row(match: re.Match[str]) -> str:
        return f"{_clean_html_cell(match.group('label'))} {_clean_html_cell(match.group('value'))}"

    normalized = _HTML_TABLE_ROW.sub(replace_row, content)
    return _HTML_TABLE_TAG.sub("\n", normalized)


def _clean_html_cell(value: str) -> str:
    return html.unescape(_HTML_TAG.sub("", value)).strip()
