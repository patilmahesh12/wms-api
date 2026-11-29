from django.core.management.base import BaseCommand
from django.utils import timezone
from warehouse.models import Location, PalletStatus, OccupancySnapshot


class Command(BaseCommand):
    help = "Record end-of-day OccupancySnapshot for today based on live storage location occupancy."

    def handle(self, *args, **options):
        today = timezone.now().date()
        # Count storage locations (24 total, A1 transfer point excluded)
        occupied = Location.objects.filter(
            is_transfer_point=False,
            pallets__status=PalletStatus.IN_STOCK
        ).distinct().count()
        free = 24 - occupied

        snapshot, created = OccupancySnapshot.objects.update_or_create(
            date=today,
            defaults={
                'occupied_count': occupied,
                'free_count': free,
            }
        )
        action = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} OccupancySnapshot for {today}: {occupied} occupied, {free} free (total storage: 24)."
            )
        )
