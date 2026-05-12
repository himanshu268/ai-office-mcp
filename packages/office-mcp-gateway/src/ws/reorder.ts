/**
 * Event reorder buffer — holds events for up to 200ms to fix out-of-order delivery.
 */

interface BufferedEvent {
  event: Record<string, unknown>;
  receivedAt: number;
}

export class ReorderBuffer {
  private buffer: Map<string, BufferedEvent[]> = new Map(); // agent_id → events
  private bufferMs: number;
  private flushCallback: (events: Record<string, unknown>[]) => void;
  private timer: ReturnType<typeof setInterval> | null = null;

  constructor(bufferMs: number, flushCallback: (events: Record<string, unknown>[]) => void) {
    this.bufferMs = bufferMs;
    this.flushCallback = flushCallback;
  }

  /**
   * Add an event to the reorder buffer.
   */
  add(event: Record<string, unknown>): void {
    const agentId = (event.agent_id as string) ?? "__session__";

    if (!this.buffer.has(agentId)) {
      this.buffer.set(agentId, []);
    }

    this.buffer.get(agentId)!.push({
      event,
      receivedAt: Date.now(),
    });

    // Start flush timer if not running
    if (!this.timer) {
      this.timer = setInterval(() => this.flush(), this.bufferMs);
    }
  }

  /**
   * Flush buffered events that have been held long enough.
   */
  flush(): void {
    const now = Date.now();
    const ready: Record<string, unknown>[] = [];

    for (const [agentId, events] of this.buffer.entries()) {
      // Sort by sequence number within each agent
      events.sort((a, b) => {
        const seqA = (a.event.sequence_number as number) ?? 0;
        const seqB = (b.event.sequence_number as number) ?? 0;
        return seqA - seqB;
      });

      // Release events that have waited long enough
      const remaining: BufferedEvent[] = [];
      for (const buffered of events) {
        if (now - buffered.receivedAt >= this.bufferMs) {
          ready.push(buffered.event);
        } else {
          remaining.push(buffered);
        }
      }

      if (remaining.length > 0) {
        this.buffer.set(agentId, remaining);
      } else {
        this.buffer.delete(agentId);
      }
    }

    if (ready.length > 0) {
      // Sort all ready events by timestamp for cross-agent ordering
      ready.sort((a, b) => {
        const tA = a.timestamp as string;
        const tB = b.timestamp as string;
        return tA.localeCompare(tB);
      });

      this.flushCallback(ready);
    }

    // Stop timer if buffer is empty
    if (this.buffer.size === 0 && this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  /**
   * Force flush all remaining events.
   */
  flushAll(): void {
    const all: Record<string, unknown>[] = [];
    for (const events of this.buffer.values()) {
      for (const buffered of events) {
        all.push(buffered.event);
      }
    }
    this.buffer.clear();
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = null;
    }
    if (all.length > 0) {
      this.flushCallback(all);
    }
  }
}
