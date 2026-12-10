import { z } from 'zod';

// Wire DTOs mirror the strict Pydantic game/session schemas, independently of A's proposal.
// Reject integers that JavaScript cannot represent exactly rather than silently rounding IDs.
const integer = z.number().int().min(0).max(Number.MAX_SAFE_INTEGER);
const text = z.string().min(1);
export const backendSceneSchema = z.strictObject({
  location_id: text, character_id: text, emotion: z.string(), revision: integer,
});
export const backendStorySchema = z.strictObject({
  active_event_id: text.nullable(),
  event_status: z.record(z.string(), z.enum(['LOCKED', 'ACTIVE', 'COMPLETED'])),
  event_results: z.record(z.string(), z.string()), ending_id: z.enum(['NORMAL', 'BAD', 'HAPPY']).nullable(),
}).refine(s => {
  const active = Object.keys(s.event_status).filter(k => s.event_status[k] === 'ACTIVE');
  return s.active_event_id === null ? active.length === 0
    : s.ending_id === null && active.length === 1 && active[0] === s.active_event_id;
}, 'Inconsistent active story');
export const backendStateSchema = z.strictObject({
  session_id: text, state_version: integer, world_id: text, scenario_version: integer.min(1),
  scenario_digest: z.string().regex(/^[0-9a-f]{64}$/).nullable(),
  scene: backendSceneSchema, story: backendStorySchema,
  relationships: z.record(z.string(), z.strictObject({
    affection: integer.max(100), trust: integer.max(100),
    status: z.enum(['NEW', 'ACQUAINTED', 'FRIENDS', 'DATING', 'BROKEN_UP', 'ENGAGED']),
  })),
  pending_actions: z.array(z.strictObject({ action_id: z.string(), action_type: z.string(),
    target_id: z.string(), status: z.enum(['PROPOSED', 'ACCEPTED']) })),
}).refine(s => Object.hasOwn(s.relationships, s.scene.character_id), 'Missing relationship');
export const backendMessageSchema = z.strictObject({
  message_id: integer.min(1), turn_id: z.string(), created_at: z.string(),
  speaker: z.enum(['PLAYER', 'CHARACTER']), character_id: z.string().nullable(),
  content: z.string().min(1).max(8000),
}).refine(m => (m.speaker === 'CHARACTER') === Boolean(m.character_id), 'Invalid speaker');
export const backendPageSchema = z.strictObject({
  messages: z.array(backendMessageSchema), next_before_id: integer.min(1).nullable(),
}).refine(p => p.messages.every((m, i) => i === 0 || m.message_id > p.messages[i - 1].message_id), 'Unordered LOG');
export const backendTurnSchema = z.strictObject({
  turn_id: z.string(), state_version: integer.min(1), messages: z.array(backendMessageSchema),
  scene: backendSceneSchema, story: backendStorySchema,
}).refine(t => t.messages.length === 2 && t.messages[0].speaker === 'PLAYER'
  && t.messages[1].speaker === 'CHARACTER' && t.messages[0].message_id < t.messages[1].message_id
  && t.messages.every(m => m.turn_id === t.turn_id), 'Invalid committed turn');
export const backendCreateSchema = z.strictObject({ state: backendStateSchema, session_token: z.string().min(1).max(256) });
export const backendErrorSchema = z.strictObject({ detail: z.strictObject({
  code: text, message: z.string(), issues: z.array(z.strictObject({
    loc: z.array(z.union([z.string(), z.number().int()])), type: z.string(),
  })).nullable().optional(),
}) });
export type BackendState = z.infer<typeof backendStateSchema>;
export type BackendMessage = z.infer<typeof backendMessageSchema>;
export type BackendTurn = z.infer<typeof backendTurnSchema>;
