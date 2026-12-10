// Validation entry only. No Firebase SDK login or real account data.
import type { User } from 'firebase/auth';
import { ReviewError } from '../src/services/review';
export type FixtureRole='owner'|'admin'|'reviewer'|'other';
let selected:FixtureRole='owner';
let current={uid:'fixture_owner',getIdToken:async()=> 'fixture-owner'} as unknown as User;
export function selectFixture(role:FixtureRole){selected=role;current={uid:'fixture_'+role,getIdToken:async()=> 'fixture-'+role} as unknown as User;}
export function firebaseAuth(){return {currentUser:current};}
export function firebaseMessage(code:string){return 'Fixture API: '+code;}
export async function firebaseRequest(path:string,method='GET',body?:unknown,options:{signal?:AbortSignal;user?:User}={}){
 const user=options.user??current;if(user!==current)throw new ReviewError('UNAUTHORIZED');
 const response=await fetch(path,{method,headers:{Authorization:'Bearer fixture-'+selected,...(body===undefined?{}:{'Content-Type':'application/json'})},signal:options.signal,...(body===undefined?{}:{body:JSON.stringify(body)})});
 if(user!==current)throw new ReviewError('UNAUTHORIZED');if(!response.ok){let code='HTTP_ERROR';try{code=(await response.json()).code??code;}catch{}throw new ReviewError(code);}
 return response;
}
export async function firebaseImage(path:string,signal?:AbortSignal){const response=await firebaseRequest(path,'GET',undefined,{signal});return URL.createObjectURL(await response.blob());}
