/**
 * Redis client and stream consumer for the gateway.
 */

import { createClient, type RedisClientType } from "redis";

export type RedisClient = RedisClientType;

export async function createRedisClient(url: string): Promise<RedisClient> {
  const client = createClient({ url }) as RedisClient;
  client.on("error", (err) => console.error("[Redis]", err));
  await client.connect();
  console.log("[Redis] Connected to", url);
  return client;
}

/**
 * Read events from a session's Redis stream.
 */
export async function readStreamEvents(
  client: RedisClient,
  sessionId: string,
  lastId: string = "0-0",
  count: number = 100,
  blockMs: number = 0
): Promise<Array<{ id: string; data: Record<string, unknown> }>> {
  const streamKey = `session:${sessionId}:events`;

  try {
    const results = await client.xRead(
      { key: streamKey, id: lastId },
      { COUNT: count, BLOCK: blockMs }
    );

    if (!results || results.length === 0) return [];

    const events: Array<{ id: string; data: Record<string, unknown> }> = [];
    for (const stream of results) {
      for (const message of stream.messages) {
        try {
          const data = JSON.parse(message.message.data as string);
          events.push({ id: message.id, data });
        } catch {
          console.error("[Redis] Failed to parse event:", message.id);
        }
      }
    }
    return events;
  } catch (err) {
    if ((err as Error).message?.includes("NOGROUP")) return [];
    throw err;
  }
}
