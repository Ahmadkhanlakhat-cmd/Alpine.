import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import axios from 'axios';
import {credentialFile, readCredentialStore, verifyCredentialDirectory} from './gateway_credentials.js';
import {importLegacySession} from './session_import.js';
import {checkSessionEligibility} from './session_eligibility.js';

const [option, target, confirmation, owner, ...rest] = process.argv.slice(2);
const id = Number(target);
if (option !== '--restaurant-id' || confirmation !== '--confirm-ownership'
    || String(id) !== target || target !== owner || rest.length) {
    console.error('Usage: node import_legacy_session.js --restaurant-id ID --confirm-ownership ID');
    process.exit(1);
}

const root = fileURLToPath(new URL('./sessions/', import.meta.url));
const source = fileURLToPath(new URL('./auth_info_baileys/', import.meta.url));
try {
    verifyCredentialDirectory(credentialFile);
    verifyCredentialDirectory(join(root, '.acl-check'));
    verifyCredentialDirectory(join(source, '.acl-check'));
    if (!await checkSessionEligibility(id, process.env.FASTAPI_URL || 'http://127.0.0.1:8000/api/chat',
        readCredentialStore(), axios.get)) throw new Error();
    importLegacySession(root, source, id, Number(owner));
    console.log('Legacy session imported.');
} catch {
    console.error('Legacy import refused or incomplete. Check ownership, protected storage and import state.');
    process.exitCode = 1;
}
