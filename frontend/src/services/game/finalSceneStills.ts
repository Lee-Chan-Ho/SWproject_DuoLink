const locationStills: Readonly<Record<string, string>> = {
  loc_classroom: 'classroom-team',
  loc_library: 'library-study',
  loc_cafe: 'cafe-conversation',
  loc_campus: 'campus-walk',
  loc_festival: 'festival-walk',
  loc_home: 'home-conversation',
  loc_office: 'office-conversation',
  loc_park: 'park-conversation',
};

export function finalSceneStill(locationId: string, activeEventId: string | null, sceneEventId: string | null) {
  const presentation = locationId === 'loc_classroom'
    && [activeEventId, sceneEventId].includes('event_05_presentation');
  const file = presentation ? 'classroom-presentation' : locationStills[locationId];
  return file ? `${import.meta.env.BASE_URL}media/story-scenes/${file}.webp` : undefined;
}
