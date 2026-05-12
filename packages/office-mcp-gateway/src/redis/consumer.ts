/**
 * Redis stream consumer — continuously reads events and dispatches to callbacks.
 */

import type { RedisClient } from "./client.js";
import { readStreamEvents } from "./client.js";

export type EventCallback = (event: Record<string, unknown>) => void;

export class StreamConsumer {
  private redis: RedisClient;
  private subscriptions: Map<string, { lastId: string; callbacks: Set<EventCallback> }> = new Map();
  private running = false;
  private pollInterval: ReturnType<typeof setInterval> | null = null;

  constructor(redis: RedisClient) {
    this.redis = redis;
  }

  /**
   * Subscribe to a session's event stream.
   */
  subscribe(sessionId: string, callback: EventCallback, lastId: string = "$"): void {
    if (!this.subscriptions.has(sessionId)) {
      this.subscriptions.set(sessionId, { lastId, callbacks: new Set() });
    }
    const sub = this.subscriptions.get(sessionId)!;
    sub.callbacks.add(callback);

    // If requesting replay from beginning, update lastId
    if (lastId !== "$" && lastId < sub.lastId) {
      sub.lastId = lastId;
    }
  }

  /**
   * Unsubscribe a callback from a session.
   */
  unsubscribe(sessionId: string, callback: EventCallback): void {
    const sub = this.subscriptions.get(sessionId);
    if (sub) {
      sub.callbacks.delete(callback);
      if (sub.callbacks.size === 0) {
        this.subscriptions.delete(sessionId);
      }
    }
  }

  /**
   * Start the consumer polling loop.
   */
  start(): void {
    if (this.running) return;
    this.running = true;
    this.poll();
    console.log("[StreamConsumer] Started");
  }

  /**
   * Stop the consumer.
   */
  stop(): void {
    this.running = false;
    if (this.pollInterval) {
      clearInterval(this.pollInterval);
      this.pollInterval = null;
    }
    console.log("[StreamConsumer] Stopped");
  }

  private async poll(): Promise<void> {
    while (this.running) {
      for (const [sessionId, sub] of this.subscriptions.entries()) {
        if (sub.callbacks.size === 0) continue;

        try {
          const events = await readStreamEvents(
            this.redis,
            sessionId,
            sub.lastId,
            100,
            100 // 100ms block
          );

          for (const event of events) {
            sub.lastId = event.id;
            for (const cb of sub.callbacks) {
              try {
                cb(event.data);
              } catch (err) {
                console.error("[StreamConsumer] Callback error:", err);
              }
            }
          }
        } catch (err) {
          console.error(`[StreamConsumer] Error reading ${sessionId}:`, err);
        }
      }

      // Small delay to prevent tight loop when no subscriptions have data
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
  }
}
