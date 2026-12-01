"""The structured answers the agent must return."""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class DocType(str, Enum):
    msa = "msa"
    enterprise_agreement = "enterprise_agreement"
    order_form = "order_form"
    renewal_order_form = "renewal_order_form"
    amendment = "amendment"
    sow = "sow"
    nda = "nda"
    other_agreement = "other_agreement"
    invoice = "invoice"
    purchase_order = "purchase_order"
    insurance_certificate = "insurance_certificate"
    vendor_form = "vendor_form"
    notes = "notes"
    pricing_worksheet = "pricing_worksheet"
    other_non_contract = "other_non_contract"


class Document(BaseModel):
    title: str = Field(description="Title as written on the document, e.g. 'Second Amendment to Order Form OF-1001'.")
    pages: str = Field(description="Page range within the file, e.g. '1-6'.")
    doc_type: DocType
    is_contract: bool = Field(description="True for a binding agreement or amendment between the vendor and the customer (MSA, EA, order form, renewal, amendment, SOW, NDA), including drafts and unsigned copies. False for invoices, POs, certificates, forms, notes, worksheets.")
    is_contract_reason: str = Field(description="One sentence citing what in the document decides this.")
    customer_legal_name: Optional[str] = Field(description="The customer's full legal name exactly as the document states it. Null if none is stated.")
    vendor_name: Optional[str]
    document_number: Optional[str] = Field(description="This document's own identifier, e.g. 'OF-1001', 'MSA-8001', 'SOW-1403', 'EA-9001'.")
    amendment_number: Optional[int] = Field(description="1 for a First Amendment / Amendment No. 1, 2 for Second, etc. Read it from the document text, not the filename.")
    references: list[str] = Field(description="Identifiers of other agreements this one amends, renews or is governed by, e.g. ['OF-1001', 'MSA-1000'].")
    effective_date: Optional[str] = Field(description="YYYY-MM-DD date this document itself takes effect. For an amendment, the amendment's own effective date, not the parent agreement's date.")
    execution_date: Optional[str] = Field(description="YYYY-MM-DD of the latest signature date shown, if any.")
    execution_status: Literal["fully_executed", "partially_signed", "unsigned", "draft", "unknown"]
    entity_note: Optional[str] = Field(description="Any statement of a customer name change, assignment, merger or affiliate relationship. Null if none.")
    filename_mismatch: Optional[str] = Field(description="If the file name or folder implies a different customer, document type, or amendment number than the content, say so. Null otherwise.")


class FileAnalysis(BaseModel):
    readable: bool = Field(description="False if the content is empty, corrupt or illegible.")
    documents: list[Document]
    notes: Optional[str]


class Customer(BaseModel):
    canonical_name: str = Field(description="The customer's legal name in its most complete form.")
    aliases: list[str] = Field(description="Other names or spellings seen for this same customer.")
    document_ids: list[str]
    reasoning: str = Field(description="Why these documents belong to one customer; cite shared agreement numbers where they exist.")


class Grouping(BaseModel):
    customers: list[Customer]
    no_customer: list[str] = Field(description="IDs of documents that name no customer.")
