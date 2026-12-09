import type { BackendState, BackendMessage, BackendTurn } from '../../types/backendGame';
import { snapshotSchema, messageSchema } from '../../types/game';

export const backendMessageId = (id: BackendMessage['message_id']) => 'bmsg_' + id;

export function backendMessage(message: BackendMessage) {
  return messageSchema.parse({ message_id: backendMessageId(message.message_id), sequence: message.message_id,
    turn_id: message.turn_id, speaker: message.speaker, character_id: message.character_id, content: message.content });
}
export function backendSnapshot(state: BackendState, messages: BackendMessage[], requestId = 'local_restore', receipt?: BackendTurn) {
  // These IDs describe only a local neutral view. Never send them to Media APIs.
  const context_id = 'local_b_view_' + state.session_id + '_' + state.state_version;
  const key = { session_id: state.session_id, state_version: state.state_version,
    scene_id: 'local_b_scene_' + state.scene.revision, scene_revision: state.scene.revision };
  return snapshotSchema.parse({ request_id: requestId, turn_id: 'local_b_turn_' + state.state_version,
    context_id, session_id: state.session_id, state_version: state.state_version,
    messages: messages.map(backendMessage), backend: state, ...(receipt ? { backend_receipt: receipt } : {}),
    scene: { ...key, location_id: state.scene.location_id, time_of_day: 'UNAVAILABLE',
      characters: [{ character_id: state.scene.character_id, appearance_id: 'local_unknown',
        emotion: state.scene.emotion, outfit_id: null, pose: null }], event_id: state.story.active_event_id,
      ending_id: state.story.ending_id, generation_allowed: false },
    composition: { ...key, schema_version: '1.1', context_id, composition_id: 'local_b_placeholder',
      composition_revision: 1, render_mode: 'LAYERED', logical_size: { width: 1920, height: 1080 },
      elements: [{ element_id: 'local_background', asset_id: 'local_backend_placeholder', layer: 'BACKGROUND',
        anchor: 'center', x: 0.5, y: 0.5, scale: 1, reference_height: 1080, z_index: 0, visible: true, intent_hash: null }],
      full_cg_asset_id: null, pending_job_ids: [], fallback_used: true },
  });
}
