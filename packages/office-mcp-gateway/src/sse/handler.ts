/**
 * SSE (Server-Sent Events) handler — fallback for corporate proxy environments.
 */

import type { Request, Response } from "express";
import type { StreamConsumer, EventCallback } from "../redis/consumer.js";

export class SSEHandler {
  private consumer: StreamConsumer;
  private activeConnections: Set<Response> = new Set();

  constructor(consumer: StreamConsumer) {
    this.consumer = consumer;
  }

  /**
   * Handle SSE connection request.
   * GET /api/v1/sessions/:id/stream
   */
  handleConnection(req: Request, res: Response): void {
    const sessionId = req.params.id;
    if (!sessionId) {
      res.status(400).json({ error: "session_id required" });
      return;
    }

    // Set SSE headers
    res.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no", // Disable nginx buffering
    });

    this.activeConnections.add(res);

    // Support Last-Event-ID for reconnection
    const lastEventId = req.headers["last-event-id"] as string | undefined;
    const startId = lastEventId ?? "$";

    // Subscribe to Redis stream
    const callback: EventCallback = (event) => {
      if (res.writableEnded) return;

      const eventId = (event.event_id as string) ?? "";
      const eventType = (event.event_type as string) ?? "event";

      res.write(`id: ${eventId}\n`);
      res.write(`event: ${eventType}\n`);
      res.write(`data: ${JSON.stringify(event)}\n\n`);
    };

    this.consumer.subscribe(sessionId, callback, startId);

    // Keep-alive ping every 15 seconds
    const keepAlive = setInterval(() => {
      if (res.writableEnded) {
        clearInterval(keepAlive);
        return;
      }
      res.write(": ping\n\n");
    }, 15000);

    // Cleanup on disconnect
    req.on("close", () => {
      clearInterval(keepAlive);
      this.consumer.unsubscribe(sessionId, callback);
      this.activeConnections.delete(res);
      console.log(`[SSE] Client disconnected from ${sessionId.substring(0, 8)}...`);
    });

    console.log(`[SSE] Client connected to session ${sessionId.substring(0, 8)}...`);
  }

  get connectionCount(): number {
    return this.activeConnections.size;
  }
}
