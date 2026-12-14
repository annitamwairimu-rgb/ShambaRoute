import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create the configured ShambaRoute superuser if it does not exist."

    def handle(self, *args, **options):
        username = os.getenv("SHAMBAROUTE_ADMIN_USERNAME", "").strip()
        password = os.getenv("SHAMBAROUTE_ADMIN_PASSWORD", "")
        email = os.getenv("SHAMBAROUTE_ADMIN_EMAIL", "").strip()

        if not username and not password:
            self.stdout.write("No bootstrap admin configured; skipping.")
            return
        if not username or not password:
            raise CommandError(
                "Set both SHAMBAROUTE_ADMIN_USERNAME and SHAMBAROUTE_ADMIN_PASSWORD."
            )

        User = get_user_model()
        user = User._default_manager.filter(**{User.USERNAME_FIELD: username}).first()
        if user:
            if not user.is_superuser:
                raise CommandError(
                    "That username already belongs to a non-superuser. Choose another username."
                )
            self.stdout.write("Configured superuser already exists; skipping.")
            return

        User._default_manager.create_superuser(
            username=username,
            email=email,
            password=password,
            role=User.Role.ADMIN,
        )
        self.stdout.write("Configured ShambaRoute superuser created.")
