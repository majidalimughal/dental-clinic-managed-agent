from __future__ import annotations

import enum


class ProjectStatus(enum.StrEnum):
    DRAFT = "draft"          # created, never started
    STARTING = "starting"    # creating the managed agent session
    RUNNING = "running"      # session active, runner attached
    STOPPING = "stopping"    # interrupt sent, waiting for idle
    STOPPED = "stopped"      # interrupted by the user (resumable)
    COMPLETED = "completed"  # agent finished normally
    PAUSED = "paused"        # session budget reached (resumable after budget change)
    FAILED = "failed"        # unrecoverable error


class SessionStatus(enum.StrEnum):
    CREATED = "created"
    RUNNING = "running"
    IDLE = "idle"
    INTERRUPTED = "interrupted"
    COMPLETED = "completed"
    BUDGET_REACHED = "budget_reached"
    FAILED = "failed"
    TERMINATED = "terminated"
    DELETED = "deleted"


class ResearchStatus(enum.StrEnum):
    PENDING = "pending"
    RESEARCHED = "researched"
    PARTIAL = "partial"      # saved but with low evidence coverage
    FAILED = "failed"


class ApprovalStatus(enum.StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class FindingCategory(enum.StrEnum):
    WEBSITE_QUALITY = "website_quality"
    MOBILE_USABILITY = "mobile_usability"
    NAVIGATION = "navigation"
    CONTACT_ACCESSIBILITY = "contact_accessibility"
    BOOKING = "booking"
    AFTER_HOURS = "after_hours"
    PERFORMANCE = "performance"
    ENQUIRY = "enquiry"
    CHAT = "chat"
    SEO = "seo"
    BUSINESS_INFO = "business_info"
    OTHER = "other"


class ServiceName(enum.StrEnum):
    AI_VOICE_RECEPTIONIST = "AI Voice Receptionist"
    AI_WEBSITE_CHATBOT = "AI Website Chatbot"
    APPOINTMENT_AUTOMATION = "Appointment Automation"
    WEBSITE_AND_SEO = "Website & SEO"
