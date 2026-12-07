// Only this explicit validation config substitutes synthetic identity; product config is unchanged.
import { mergeConfig } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import base from './vite.config';
const root=path.dirname(fileURLToPath(import.meta.url));
const target=path.join(root,'src/services/firebaseAuth');
export default mergeConfig(base,{plugins:[{name:'isolated-fixture-auth',enforce:'pre',resolveId(source:string,importer:string|undefined){
 if(importer&&source.startsWith('.')){const resolved=path.resolve(path.dirname(importer.split('?')[0]),source);if(resolved===target||resolved===target+'.ts')return path.join(root,'e2e-fixtures/firebaseAuth.ts');}
 return null;
}}]});
