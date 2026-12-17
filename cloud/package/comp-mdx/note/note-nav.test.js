import test from 'node:test';
import assert from 'node:assert/strict';
import { linkKeyBuild, linkKeyOfSearchGet, linkKeyRead, placeBuild, placeRead, sharedUrlBuild } from './note-nav.js';

test('a place is built and read back', () => {
	assert.equal(placeBuild('v1'), 'v1');
	assert.equal(placeBuild('v1', 't', 'abc'), 'v1/t/abc');
	assert.equal(placeBuild('v1', 'n', 'abc'), 'v1/n/abc');
	assert.equal(placeBuild('v1', 'x', 'abc'), 'v1');
	assert.equal(placeBuild('', 't', 'abc'), '');
	assert.deepEqual(placeRead('v1/t/abc'), { head: 'v1', kind: 't', id: 'abc' });
	assert.deepEqual(placeRead('/v1/n/abc'), { head: 'v1', kind: 'n', id: 'abc' });
	assert.deepEqual(placeRead('v1'), { head: 'v1', kind: '', id: '' });
	assert.deepEqual(placeRead('v1/t'), { head: 'v1', kind: '', id: '' });
	assert.deepEqual(placeRead(''), { head: '', kind: '', id: '' });
});

test('the key of a link', () => {
	assert.deepEqual(linkKeyRead('w7abc.tok123'), { serviceId: 'w7abc', token: 'tok123' });
	assert.equal(linkKeyRead('nothing'), null);
	assert.equal(linkKeyBuild('a', 'b'), 'a.b');
	assert.equal(linkKeyBuild('', 'b'), '');
	assert.equal(linkKeyOfSearchGet('?portal=x&link=a.b'), 'a.b');
	assert.equal(linkKeyOfSearchGet(''), '');
});

test('the address a link opens keeps the portal and drops the place of an earlier reader', () => {
	const url = sharedUrlBuild('?portal=frontend:abc/shared&at=old', 's1.tok', 'https://page.example/site/');
	assert.equal(url, 'https://page.example/site/?portal=frontend%3Aabc%2Fshared&link=s1.tok');
	assert.equal(sharedUrlBuild('', 's1.tok', 'https://page.example/'), '');
	assert.equal(sharedUrlBuild('https://shared.example/', '', undefined), '');
});
