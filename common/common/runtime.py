"""Process settings applied once, when a service has finished loading."""
import gc


def settle_memory() -> None:
    """Keeps start-up objects out of garbage collection.

    The libraries leave several hundred thousand permanent objects. Python scanned all of them again and
    again during requests, which took a fifth of the booking service's processor time under load.
    """
    gc.collect()
    gc.freeze()
    gc.set_threshold(20000, 20, 20)
