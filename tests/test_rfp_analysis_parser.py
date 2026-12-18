# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License.

from textwrap import dedent

from rfp_analysis import parse_rfp_analysis


def test_extracts_customer_capabilities_and_smes():
    content = dedent("""\
        REQUEST FOR PROPOSAL
        Customer: Contoso Ltd.

        3. SCOPE & REQUIRED CAPABILITIES
        3.1 Azure AI
        - Natural-language support assistant.
        3.2 Data Platform
        - Scalable lakehouse and analytics.
        3.3 Identity & Security
        - Single sign-on and conditional access.

        4. NON-FUNCTIONAL REQUIREMENTS
        4.1 Availability
        """)

    result = parse_rfp_analysis(content)

    assert result.customer == "Contoso Ltd."
    assert result.required_capabilities == ["Azure AI", "Data Platform", "Identity & Security"]
    assert result.recommended_smes == ["AI Specialist", "Data Platform Engineer", "Security Architect"]


def test_handles_markdown_layout_output():
    content = dedent("""\
        # Request for proposal
        Organization - Fabrikam, Inc.

        ## 2. Required Capabilities
        ### 2.1 Integration & Automation
        Event-driven integration is required.
        ### 2.2 Observability & Operations
        Monitoring and runbooks are required.

        ## 3. Deliverables
        """)

    result = parse_rfp_analysis(content)

    assert result.customer == "Fabrikam, Inc."
    assert result.required_capabilities == ["Integration & Automation", "Observability & Operations"]
    assert result.recommended_smes == ["Integration Architect", "Cloud Operations Specialist"]


def test_handles_content_understanding_html_tables():
    content = dedent("""\
        # Request for proposal

        <table>
        <tr>
        <td>Customer:</td>
        <td>Contoso Ltd.</td>
        </tr>
        </table>

        ## 3. Scope & Required Capabilities
        ### 3.1 Azure AI
        ### 3.2 Data Platform
        ## 4. Deliverables
        """)

    result = parse_rfp_analysis(content)

    assert result.customer == "Contoso Ltd."
    assert result.required_capabilities == ["Azure AI", "Data Platform"]
    assert result.recommended_smes == ["AI Specialist", "Data Platform Engineer"]


def test_handles_label_and_value_on_separate_ocr_lines():
    content = dedent("""\
        Customer :
        Contoso Ltd.
        3. REQUIRED CAPABILITIES
        3.1 Azure AI
        4. DELIVERABLES
        """)

    result = parse_rfp_analysis(content)

    assert result.customer == "Contoso Ltd."
    assert result.required_capabilities == ["Azure AI"]


def test_does_not_use_section_heading_for_blank_customer():
    content = dedent("""\
        Customer:

        3. REQUIRED CAPABILITIES
        3.1 Azure AI
        """)

    result = parse_rfp_analysis(content)

    assert result.customer == "Unknown customer"
    assert result.required_capabilities == ["Azure AI"]


def test_stops_blank_customer_at_next_field():
    content = dedent("""\
        Customer:
        Date: September 16, 2026
        Organization: Fabrikam, Inc.

        3. REQUIRED CAPABILITIES
        3.1 Data Platform
        """)

    result = parse_rfp_analysis(content)

    assert result.customer == "Fabrikam, Inc."


def test_ignores_required_capabilities_in_prose():
    content = dedent("""\
        Customer: Contoso Ltd.
        The following are required capabilities for this engagement.

        3. REQUIRED CAPABILITIES
        3.1 Integration & Automation
        4. DELIVERABLES
        """)

    result = parse_rfp_analysis(content)

    assert result.required_capabilities == ["Integration & Automation"]


def test_returns_safe_defaults_for_empty_content():
    result = parse_rfp_analysis(None)

    assert result.customer == "Unknown customer"
    assert result.required_capabilities == []
    assert result.recommended_smes == []
