"""Valid example payloads used across tests (fictional clinic, reserved-looking data)."""

from __future__ import annotations

import copy
from typing import Any

INITIAL_EMAIL = (
    "Hi Bright Smile team,\n\n"
    "I was looking at your website and noticed that appointments are booked by calling the "
    "practice during opening hours, and I couldn't find an online booking option on the contact page. "
    "We help dental practices add an AI voice receptionist that answers routine calls, takes booking "
    "requests out of hours and passes anything complex to your team. It can mean fewer missed enquiries "
    "without adding front-desk workload.\n\n"
    "Would you be open to a 15-minute call next week to see if it fits?\n\n"
    "Best regards,\n[Your Name]\n[Your Company]"
)
FOLLOWUP_ONE = (
    "Hi again, just following up on my note about handling booking calls out of hours. "
    "Happy to share a short demo recording if that's easier than a call. Would a 15-minute chat work?"
)
FOLLOWUP_TWO = (
    "Hi, I don't want to clutter your inbox. Are you the right person to speak to about patient "
    "enquiries and bookings? If not, I'd be grateful if you could point me to the right colleague."
)


def clinic_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "business_name": "Bright Smile Dental",
        "website": "https://www.brightsmile-dental.co.uk/",
        "address": "12 High Street, Exampleton",
        "city": "London",
        "country": "United Kingdom",
        "phone": "+44 20 7946 0000",
        "public_email": "hello@brightsmile-dental.co.uk",
        "contact_url": "https://www.brightsmile-dental.co.uk/contact",
        "business_description": "Family dental practice offering general and cosmetic dentistry.",
        "opening_hours": "Mon-Fri 9:00-17:30",
        "services_offered": ["Check-ups", "Hygiene", "Teeth whitening"],
        "source_urls": [
            "https://www.brightsmile-dental.co.uk/",
            "https://www.brightsmile-dental.co.uk/contact",
        ],
        "findings": [
            {
                "category": "booking",
                "observation": "Appointments are booked by phone only.",
                "why_it_matters": "Patients cannot book outside opening hours.",
                "evidence": "Contact page states: 'To book an appointment please call the practice.'",
                "source_url": "https://www.brightsmile-dental.co.uk/contact",
                "confidence": 0.95,
                "is_verified": True,
                "recommended_service": "AI Voice Receptionist",
            },
            {
                "category": "chat",
                "observation": "No live chat or chatbot widget found in the fetched homepage HTML.",
                "why_it_matters": "Visitors with quick questions must call or email.",
                "evidence": "Homepage HTML contains no chat widget script or element.",
                "source_url": "https://www.brightsmile-dental.co.uk/",
                "confidence": 0.7,
                "is_verified": True,
                "recommended_service": "AI Website Chatbot",
            },
            {
                "category": "after_hours",
                "observation": "Likely no way to request appointments after hours.",
                "why_it_matters": "After-hours enquiries may go unanswered.",
                "evidence": "Inferred from phone-only booking and published opening hours.",
                "source_url": None,
                "confidence": 0.5,
                "is_verified": False,
                "recommended_service": "AI Voice Receptionist",
            },
        ],
        "recommended_services": [
            {"service_name": "AI Voice Receptionist", "explanation": "Phone-only booking with fixed hours; a voice receptionist can take after-hours booking requests.", "priority": 1},
            {"service_name": "AI Website Chatbot", "explanation": "No chat on site; a chatbot can answer approved FAQs and capture enquiries.", "priority": 2},
        ],
        "lead_score": {
            "website_quality": {"score": 10, "reasons": ["Clear but basic site."], "finding_indexes": [1]},
            "booking_experience": {"score": 22, "reasons": ["Phone-only booking."], "finding_indexes": [0]},
            "enquiry_accessibility": {"score": 12, "reasons": ["Phone and email published, no form."], "finding_indexes": [1]},
            "ai_automation_opportunity": {"score": 22, "reasons": ["Call-heavy workflow, no chat."], "finding_indexes": [0, 2]},
            "public_information": {"score": 9, "reasons": ["Phone, email, hours all published."], "finding_indexes": [0]},
        },
        "opportunity_summary": "Booking relies entirely on phone calls during office hours, which suits an AI voice receptionist for after-hours requests.",
        "outreach": {
            "subject_lines": ["Booking calls at Bright Smile", "After-hours booking requests", "Quick idea for your front desk"],
            "initial_email": INITIAL_EMAIL,
            "followup_one": FOLLOWUP_ONE,
            "followup_two": FOLLOWUP_TWO,
            "linkedin_message": "Hi! I help dental practices handle booking calls with AI receptionists. Would love to connect.",
            "primary_service": "AI Voice Receptionist",
            "service_rationale": "Booking is phone-only during office hours, so after-hours calls are a clear gap.",
        },
    }
    result = copy.deepcopy(payload)
    result.update(overrides)
    return result
