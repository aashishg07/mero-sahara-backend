"""Seed the launch catalog (SRS §1.5, §4.5): Kathmandu Valley service areas,
service categories/services and expense categories. Idempotent; never touches
prices (rates are a business decision — set them in the dashboard)."""

from django.core.management.base import BaseCommand

from apps.expenses.models import ExpenseCategory
from apps.services.models import PlatformConfig, Service, ServiceArea, ServiceCategory

CATALOG = {
    ("Hospital and Healthcare Assistance", "अस्पताल तथा स्वास्थ्य सहयोग"): [
        "Accompanying parents to hospital appointments",
        "Assistance with hospital registration",
        "Helping with hospital paperwork",
        "Collecting medical reports",
        "Pharmacy visits and medicine collection",
        "Assistance during hospital admission or discharge",
    ],
    ("Government and Administrative Assistance", "सरकारी तथा प्रशासनिक सहयोग"): [
        "Government office visits",
        "Document submission",
        "Application follow-ups",
        "Certificate collection",
        "General administrative errands",
    ],
    ("Shopping and Errands", "किनमेल तथा काम-काज"): [
        "Grocery shopping",
        "Household item purchases",
        "Pharmacy purchases",
        "Package collection",
        "Local errands",
    ],
    ("General Personal Assistance", "सामान्य व्यक्तिगत सहयोग"): [
        "Accompanying parents to appointments",
        "Assistance with local travel",
        "Other approved non-medical activities",
    ],
}
AREAS = [("Kathmandu", "Kathmandu"), ("Lalitpur", "Lalitpur"), ("Bhaktapur", "Bhaktapur")]
EXPENSES = [
    "Transportation",
    "Medicine purchase",
    "Shopping items",
    "Document fees",
    "Other task-related",
]


class Command(BaseCommand):
    help = "Seed service areas, categories, services and expense categories (idempotent)."

    def handle(self, *args, **options):
        for i, ((name, name_ne), services) in enumerate(CATALOG.items()):
            cat, _ = ServiceCategory.objects.get_or_create(
                name=name, defaults={"name_ne": name_ne, "sort_order": i}
            )
            for svc in services:
                Service.objects.get_or_create(category=cat, name=svc)
        for name, city in AREAS:
            ServiceArea.objects.get_or_create(name=name, defaults={"city": city})
        for name in EXPENSES:
            ExpenseCategory.objects.get_or_create(name=name)
        PlatformConfig.get()
        self.stdout.write(
            self.style.SUCCESS("Catalog seeded. Remember to set service and assistant rates.")
        )
