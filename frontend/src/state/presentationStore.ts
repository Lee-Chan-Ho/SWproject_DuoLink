import { compositionSchema, elementSchema, type CompositionElement, type SceneComposition } from '../types/scene';
import type { GameSnapshot } from '../types/game';

export interface ElementPatch {
  context_id: string; session_id: string; state_version: number; scene_id: string; scene_revision: number;
  expected_head_revision: number; element_id: string;
  expected_element: CompositionElement | null; element: CompositionElement | null;
}
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Display-only head. GameStore activates only accepted committed snapshots; B owns game state. */
export class PresentationStore {
  private head: SceneComposition | null = null;
  getSnapshot = () => this.head;
  clear() { this.head = null; }
  activate(snapshot: GameSnapshot): SceneComposition {
    const next = compositionSchema.parse(snapshot.composition), current = this.head;
    if (current && current.session_id === next.session_id) {
      if (next.state_version < current.state_version) return current;
      if (next.state_version === current.state_version) {
        if (next.context_id !== current.context_id || next.scene_id !== current.scene_id || next.scene_revision !== current.scene_revision)
          throw new Error('PRESENTATION_CONTEXT_CONFLICT');
        if (next.composition_revision < current.composition_revision) return current;
        if (next.composition_revision === current.composition_revision && !same(next, current)) throw new Error('PRESENTATION_REVISION_CONFLICT');
      }
    }
    this.head = structuredClone(next); return this.head;
  }
  patch(patch: ElementPatch): SceneComposition | null {
    const current = this.head;
    if (!current || current.render_mode !== 'LAYERED' || patch.expected_head_revision < 1
      || patch.expected_head_revision > current.composition_revision
      || !(['context_id','session_id','state_version','scene_id','scene_revision'] as const).every(key => current[key] === patch[key])) return null;
    const previous = current.elements.find(item => item.element_id === patch.element_id) ?? null;
    // Rebase a different element's result only when the target is unchanged. Never overwrite newer work.
    if (!same(previous, patch.expected_element)) return null;
    const parsed = patch.element === null ? null : elementSchema.safeParse(patch.element);
    if (parsed && !parsed.success) return null;
    const replacement = parsed?.success ? parsed.data : null;
    if (replacement && replacement.element_id !== patch.element_id) return null;
    if (same(previous, replacement)) return current;
    const elements = current.elements.filter(item => item.element_id !== patch.element_id);
    if (replacement) elements.push(replacement);
    const result = compositionSchema.safeParse({ ...current, elements, composition_revision: current.composition_revision + 1 });
    if (!result.success) return null;
    this.head = result.data; return this.head;
  }
}
