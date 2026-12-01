import type { KeyboardEvent } from 'react';

export type ApprovalGroup = 'UNAPPROVED' | 'ACCEPTED';
const options: { value: ApprovalGroup; label: string }[] = [{ value:'UNAPPROVED',label:'미승인' },{ value:'ACCEPTED',label:'승인됨' }];
export function AssetApprovalTabs({ value, onChange, controls }: { value: ApprovalGroup; onChange(value: ApprovalGroup): void; controls: string }) {
  function keyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
    event.preventDefault();
    const index = event.key === 'Home' ? 0 : event.key === 'End' ? 1 : value === 'UNAPPROVED' ? 1 : 0;
    onChange(options[index].value);
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role=tab]')[index]?.focus();
  }
  return <div className="asset-approval-tabs" role="tablist" aria-label="자산 승인 상태" onKeyDown={keyboard}>
    {options.map(option => <button key={option.value} id={controls+'-'+option.value} type="button" role="tab" aria-controls={controls}
      aria-selected={value===option.value} tabIndex={value===option.value ? 0 : -1} onClick={() => onChange(option.value)}>{option.label}</button>)}
  </div>;
}
