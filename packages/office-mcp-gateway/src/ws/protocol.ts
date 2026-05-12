/**
 * WebSocket protocol types and message handling.
 */

import { z } from "zod";

// ── Client → Server Messages ────────────────────────────────

export const SubscribeMessage = z.object({
  type: z.literal("subscribe"),
  session_id: z.string().uuid(),
  last_seq: z.number().int().optional(),
});

export const UnsubscribeMessage = z.object({
  type: z.literal("unsubscribe"),
  session_id: z.string().uuid(),
});

export const AckMessage = z.object({
  type: z.literal("ack"),
  last_seq: z.number().int(),
});

export const ClientMessage = z.discriminatedUnion("type", [
  SubscribeMessage,
  UnsubscribeMessage,
  AckMessage,
]);

export type ClientMessage = z.infer<typeof ClientMessage>;

// ── Server → Client Messages ────────────────────────────────

export interface EventMessage {
  type: "event";
  data: Record<string, unknown>;
}

export interface ReplayStartMessage {
  type: "replay_start";
  count: number;
}

export interface ReplayEndMessage {
  type: "replay_end";
}

export interface ErrorMessage {
  type: "error";
  message: string;
}

export type ServerMessage = EventMessage | ReplayStartMessage | ReplayEndMessage | ErrorMessage;

/**
 * Parse and validate an incoming client message.
 */
export function parseClientMessage(raw: string): ClientMessage | null {
  try {
    const data = JSON.parse(raw);
    const result = ClientMessage.safeParse(data);
    if (result.success) return result.data;
    console.warn("[WS Protocol] Invalid message:", result.error.message);
    return null;
  } catch {
    console.warn("[WS Protocol] Failed to parse message");
    return null;
  }
}
