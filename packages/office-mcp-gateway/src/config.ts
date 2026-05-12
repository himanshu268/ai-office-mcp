/**
 * Gateway configuration — loaded from environment variables.
 */

export interface GatewayConfig {
  port: number;
  redisUrl: string;
  corsOrigins: string[];
  maxSendQueue: number;
  reorderBufferMs: number;
  backpressureThresholdMs: number;
}

export function loadConfig(): GatewayConfig {
  return {
    port: parseInt(process.env.GATEWAY_PORT ?? "8080", 10),
    redisUrl: process.env.REDIS_URL ?? "redis://localhost:6379",
    corsOrigins: (process.env.CORS_ORIGINS ?? "*").split(","),
    maxSendQueue: parseInt(process.env.MAX_SEND_QUEUE ?? "500", 10),
    reorderBufferMs: parseInt(process.env.REORDER_BUFFER_MS ?? "200", 10),
    backpressureThresholdMs: parseInt(process.env.BACKPRESSURE_THRESHOLD_MS ?? "2000", 10),
  };
}
