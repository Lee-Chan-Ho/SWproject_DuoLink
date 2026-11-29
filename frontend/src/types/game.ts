import { z } from 'zod';
import { backendStateSchema, backendTurnSchema } from './backendGame';
import { compositionSchema, identifier, semanticSceneSchema } from './scene';

export const messageSchema = z.strictObject({
  message_id: identifier, speaker: z.enum(['PLAYER', 'CHARACTER']),
  character_id: identifier.nullable().optional(), content: z.string().min(1).max(16000),
  turn_id: z.string().optional(),
  sequence: z.number().int().nonnegative(),
});
export const snapshotSchema = z.strictObject({
  request_id: identifier, turn_id: identifier, context_id: identifier,
  session_id: identifier, state_version: z.number().int().nonnegative(),
  backend: backendStateSchema.optional(), backend_receipt: backendTurnSchema.optional(),
  messages: z.array(messageSchema), scene: semanticSceneSchema, composition: compositionSchema,
}).refine(value => value.context_id === value.composition.context_id
  && value.session_id === value.scene.session_id && value.state_version === value.scene.state_version
  && ['session_id', 'state_version', 'scene_id', 'scene_revision'].every(key =>
    value.scene[key as keyof typeof value.scene] === value.composition[key as keyof typeof value.composition]),
  'Snapshot context mismatch').refine(value => !value.backend || (
    value.backend.session_id === value.session_id && value.backend.state_version === value.state_version
    && value.backend.scene.location_id === value.scene.location_id && value.backend.scene.revision === value.scene.scene_revision
    && value.backend.scene.character_id === value.scene.characters[0]?.character_id
    && value.backend.scene.emotion === value.scene.characters[0]?.emotion
    && value.backend.story.active_event_id === value.scene.event_id && value.backend.story.ending_id === value.scene.ending_id
  ), 'Backend view mismatch');
export const turnRequestSchema = z.strictObject({
  request_id: identifier, expected_state_version: z.number().int().nonnegative(),
  message: z.string().min(1).max(4000).refine(value => value.trim().length > 0, 'Message is empty'),
});
export const requestStatusSchema = z.discriminatedUnion('status', [
  z.strictObject({ status: z.literal('PENDING'), request_id: identifier }),
  z.strictObject({ status: z.literal('SUCCEEDED'), request_id: identifier, result: snapshotSchema }),
  z.strictObject({ status: z.literal('FAILED'), request_id: identifier, code: z.string(), retryable: z.boolean() }),
]);
export const messagePageSchema = z.strictObject({ messages: z.array(messageSchema), next_before: z.string().nullable() });
export type GameSnapshot = z.infer<typeof snapshotSchema>;
export type GameMessage = z.infer<typeof messageSchema>;
export type TurnRequest = z.infer<typeof turnRequestSchema>;
export type RequestStatus = z.infer<typeof requestStatusSchema>;
export type MessagePage = z.infer<typeof messagePageSchema>;
