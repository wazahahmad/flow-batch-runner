"""Batch and profile numbers advance separately; never wrap accounts silently."""
from dataclasses import dataclass


@dataclass
class QueueCursor:
    batch_index: int = 0
    profile_number: int = 1
    completed: int = 0
    processed: int = 0
    pause_reason: str = ''

    def advance(self, success=True):
        self.batch_index += 1
        self.profile_number += 1
        self.completed += bool(success)
        self.processed += 1
        self.pause_reason = ''

    def availability(self, total_batches, available_profile_numbers):
        if self.batch_index >= total_batches:
            return 'finished'
        if self.profile_number not in available_profile_numbers:
            self.pause_reason = 'profiles'
            return 'profiles'
        return 'ready'
