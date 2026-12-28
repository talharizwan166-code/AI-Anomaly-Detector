"""Opt-in bounded stress of this tool's OWN process; Ctrl+C stops immediately."""
import argparse
import math
import time


def run_stress(seconds, memory_mb, cpu):
    if not math.isfinite(seconds) or not 1 <= seconds <= 60:
        raise ValueError("Duration must be from 1 to 60 seconds.")
    if type(memory_mb) is not int or not 0 <= memory_mb <= 256:
        raise ValueError("Memory must be an integer from 0 to 256 MB.")
    if not cpu and not memory_mb:
        raise ValueError("Select --cpu and/or --memory-mb.")
    deadline = time.monotonic() + seconds
    memory = bytearray(memory_mb * 1024 * 1024)
    # Touch pages explicitly so the requested allocation becomes resident.
    for offset in range(0, len(memory), 4096):
        memory[offset] = 1
    while time.monotonic() < deadline:
        if cpu:
            # At most one busy Python thread, with a short yield every 50 ms.
            until = min(deadline, time.monotonic() + 0.05)
            while time.monotonic() < until:
                math.sqrt(123456.789)
            time.sleep(0.005)
        else:
            time.sleep(min(0.1, max(0, deadline - time.monotonic())))
    return len(memory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", action="store_true", help="Required explicit opt-in")
    parser.add_argument("--cpu", action="store_true", help="Use up to one logical CPU")
    parser.add_argument("--memory-mb", type=int, default=0, help="Allocate 0–256 MB in this process")
    parser.add_argument("--seconds", type=float, default=10, help="Run for 1–60 seconds")
    args = parser.parse_args()
    if not args.confirm:
        parser.error("Pass --confirm to opt in. No workload was started.")
    print("Bounded local stress started. Press Ctrl+C to stop.")
    try:
        run_stress(args.seconds, args.memory_mb, args.cpu)
    except ValueError as error:
        parser.error(str(error))
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except MemoryError:
        print("Allocation failed; workload stopped.")
        return
    print("Stress finished; memory released.")


if __name__ == "__main__":
    main()
