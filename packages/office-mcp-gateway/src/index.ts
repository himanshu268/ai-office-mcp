/**
 * AI Office MCP — Realtime Gateway
 *
 * WebSocket + SSE server that streams MCP events from Redis to frontend clients.
 */

import express from "express";
import cors from "cors";
import { WebSocketServer } from "ws";
import http from "http";
import { loadConfig } from "./config.js";
import { createRedisClient } from "./redis/client.js";
import { StreamConsumer } from "./redis/consumer.js";
import { WSHandler } from "./ws/handler.js";
import { SSEHandler } from "./sse/handler.js";

async function main(): Promise<void> {
  const config = loadConfig();

  console.log("┌─────────────────────────────────────────┐");
  console.log("│     AI Office MCP — Realtime Gateway     │");
  console.log("└─────────────────────────────────────────┘");

  // Connect to Redis
  const redis = await createRedisClient(config.redisUrl);

  // Create stream consumer
  const consumer = new StreamConsumer(redis);
  consumer.start();

  // Create handlers
  const wsHandler = new WSHandler(consumer, config);
  const sseHandler = new SSEHandler(consumer);

  // Express app
  const app = express();
  app.use(cors({ origin: config.corsOrigins }));
  app.use(express.json());

  // Health check
  app.get("/health", (_req, res) => {
    res.json({
      status: "ok",
      websocket_clients: wsHandler.clientCount,
      sse_clients: sseHandler.connectionCount,
    });
  });

  // SSE endpoint
  app.get("/api/v1/sessions/:id/stream", (req, res) => {
    sseHandler.handleConnection(req, res);
  });

  // Create HTTP server
  const server = http.createServer(app);

  // Attach WebSocket server
  const wss = new WebSocketServer({ server, path: "/ws" });
  wss.on("connection", (ws) => {
    wsHandler.handleConnection(ws);
  });

  // Start listening
  server.listen(config.port, () => {
    console.log(`[Gateway] HTTP + WebSocket on port ${config.port}`);
    console.log(`[Gateway] WebSocket: ws://localhost:${config.port}/ws`);
    console.log(`[Gateway] SSE: http://localhost:${config.port}/api/v1/sessions/:id/stream`);
    console.log(`[Gateway] Health: http://localhost:${config.port}/health`);
  });

  // Graceful shutdown
  process.on("SIGINT", async () => {
    console.log("\n[Gateway] Shutting down...");
    consumer.stop();
    wss.close();
    server.close();
    await redis.quit();
    process.exit(0);
  });
}

main().catch((err) => {
  console.error("[Gateway] Fatal error:", err);
  process.exit(1);
});
