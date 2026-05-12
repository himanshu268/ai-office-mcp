/**
 * WebSocket connection handler — manages client subscriptions and event delivery.
 */

import type { WebSocket } from "ws";
import type { StreamConsumer, EventCallback } from "../redis/consumer.js";
import type { GatewayConfig } from "../config.js";
import { parseClientMessage, type ServerMessage } from "./protocol.js";
import { ReorderBuffer } from "./reorder.js";

// State-changing event types that must never be dropped
const UNDROPABLE_TYPES = new Set([
  "agent_online", "agent_offline",
  "task_created", "task_started", "task_completed", "task_failed",
  "session_started", "session_paused", "session_resumed", "session_completed",
  "approval_requested", "approval_resolved",
]);

interface ClientState {
  sessionId: string | null;
  lastSeq: number;
  sendQueue: number;
  lastSendTime: number;
  callback: EventCallback | null;
}

export class WSHandler {
  private consumer: StreamConsumer;
  private config: GatewayConfig;
  private clients: Map<WebSocket, ClientState> = new Map();

  constructor(consumer: StreamConsumer, config: GatewayConfig) {
    this.consumer = consumer;
    this.config = config;
  }

  /**
   * Handle a new WebSocket connection.
   */
  handleConnection(ws: WebSocket): void {
    const state: ClientState = {
      sessionId: null,
      lastSeq: -1,
      sendQueue: 0,
      lastSendTime: Date.now(),
      callback: null,
    };
    this.clients.set(ws, state);

    console.log(`[WS] Client connected (${this.clients.size} total)`);

    ws.on("message", (raw) => {
      const msg = parseClientMessage(raw.toString());
      if (!msg) {
        this.send(ws, { type: "error", message: "Invalid message format" });
        return;
      }

      switch (msg.type) {
        case "subscribe":
          this.handleSubscribe(ws, state, msg.session_id, msg.last_seq);
          break;
        case "unsubscribe":
          this.handleUnsubscribe(ws, state);
          break;
        case "ack":
          state.lastSeq = msg.last_seq;
          state.sendQueue = Math.max(0, state.sendQueue - 1);
          break;
      }
    });

    ws.on("close", () => {
      this.handleUnsubscribe(ws, state);
      this.clients.delete(ws);
      console.log(`[WS] Client disconnected (${this.clients.size} total)`);
    });

    ws.on("error", (err) => {
      console.error("[WS] Client error:", err.message);
    });
  }

  private handleSubscribe(
    ws: WebSocket,
    state: ClientState,
    sessionId: string,
    lastSeq?: number
  ): void {
    // Unsubscribe from previous session if any
    if (state.sessionId && state.callback) {
      this.consumer.unsubscribe(state.sessionId, state.callback);
    }

    state.sessionId = sessionId;
    state.lastSeq = lastSeq ?? -1;

    // Create reorder buffer for this client
    const reorderBuffer = new ReorderBuffer(this.config.reorderBufferMs, (events) => {
      for (const event of events) {
        this.deliverEvent(ws, state, event);
      }
    });

    // Subscribe to Redis stream
    const startId = lastSeq !== undefined ? "0-0" : "$";
    const callback: EventCallback = (event) => {
      reorderBuffer.add(event);
    };

    state.callback = callback;
    this.consumer.subscribe(sessionId, callback, startId);

    console.log(`[WS] Subscribed to session ${sessionId.substring(0, 8)}...`);
  }

  private handleUnsubscribe(ws: WebSocket, state: ClientState): void {
    if (state.sessionId && state.callback) {
      this.consumer.unsubscribe(state.sessionId, state.callback);
      state.sessionId = null;
      state.callback = null;
    }
  }

  private deliverEvent(ws: WebSocket, state: ClientState, event: Record<string, unknown>): void {
    if (ws.readyState !== ws.OPEN) return;

    const eventType = event.event_type as string;

    // Backpressure: drop non-critical events if client is falling behind
    if (state.sendQueue >= this.config.maxSendQueue) {
      if (!UNDROPABLE_TYPES.has(eventType)) {
        return; // Drop animation-only events
      }
    }

    const timeBehind = Date.now() - state.lastSendTime;
    if (timeBehind > this.config.backpressureThresholdMs && !UNDROPABLE_TYPES.has(eventType)) {
      return; // Client > 2s behind, drop non-critical
    }

    state.sendQueue++;
    state.lastSendTime = Date.now();
    this.send(ws, { type: "event", data: event });
  }

  private send(ws: WebSocket, msg: ServerMessage): void {
    if (ws.readyState === ws.OPEN) {
      ws.send(JSON.stringify(msg));
    }
  }

  get clientCount(): number {
    return this.clients.size;
  }
}
