import test from 'node:test';
import assert from 'node:assert/strict';
import { linkKeyBuild, linkKeyOfSearchGet, linkKeyRead, placeBuild, placeRead, sharedUrlBuild } from './vault-nav.js';

test('a place is a head and a file', () => {
	assert.equal(placeBuild('v1', 'f1'), 'v1/f1');
	assert.equal(placeBuild('v1'), 'v1');
	assert.equal(placeBuild('', 'f1'), '');
	assert.deepEqual(placeRead('v1/f1'), { head: 'v1', fileId: 'f1' });
	assert.deepEqual(placeRead('v1'), { head: 'v1', fileId: '' });
	assert.deepEqual(placeRead('s1.tok/f1'), { head: 's1.tok', fileId: 'f1' });
});

test('the key of a link', () => {
	assert.deepEqual(linkKeyRead('abc.123xyz'), { serviceId: 'abc', token: '123xyz' });
	assert.equal(linkKeyRead('abc'), null);
	assert.equal(linkKeyBuild('abc', 'tok'), 'abc.tok');
	assert.equal(linkKeyOfSearchGet('?portal=x&link=abc.tok'), 'abc.tok');
	assert.equal(linkKeyOfSearchGet(''), '');
});

test('the address of a link keeps the query of the shared page', () => {
	assert.equal(sharedUrlBuild('https://x.example/p/?portal=frontend:a/shared&at=old', 'abc.tok'), 'https://x.example/p/?portal=frontend%3Aa%2Fshared&link=abc.tok');
	assert.equal(sharedUrlBuild('?portal=a', 'abc.tok', 'http://127.0.0.1:1/x/'), 'http://127.0.0.1:1/x/?portal=a&link=abc.tok');
	assert.equal(sharedUrlBuild('', 'abc.tok'), '');
});
