# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License.

import os
from pathlib import Path

import pytest
from azure.ai.contentunderstanding.aio import ContentUnderstandingClient
from azure.identity.aio import DefaultAzureCredential

from rfp_analysis import RfpDocumentAnalyzer

SAMPLE_PDF = Path(__file__).resolve().parents[1] / "sample-data" / "contoso-rfp.pdf"


@pytest.mark.integration
async def test_analyze_extracts_the_sample_pdf():
    endpoint = os.getenv("CONTENT_UNDERSTANDING_ENDPOINT")
    if not endpoint or not endpoint.strip():
        pytest.skip("Set CONTENT_UNDERSTANDING_ENDPOINT to run the live integration test.")

    async with DefaultAzureCredential() as credential:
        async with ContentUnderstandingClient(endpoint, credential) as client:
            result = await RfpDocumentAnalyzer(client).analyze(SAMPLE_PDF.read_bytes())

    assert result.customer == "Contoso Ltd."
    assert result.required_capabilities == [
        "Azure AI",
        "Data Platform",
        "Identity & Security",
        "Integration & Automation",
        "Observability & Operations",
    ]
    assert result.recommended_smes == [
        "AI Specialist",
        "Data Platform Engineer",
        "Security Architect",
        "Integration Architect",
        "Cloud Operations Specialist",
    ]
