import type { ComponentType } from 'react'
import TestServiceEndpoints from './1a-service-endpoints'
import TestDatabaseSchema from './0b-database-schema'
import TestObsidianAccessPoints from './2a-obsidian-access-points'
import TestIndexUpdateSearch from './2b-index-update-search'
import TestAsset from './4-asset'
import TestRef from './5-reference'
import { vaultStore } from '../store/vaultStore'

export type TestItemDef = {
  key: string
  testIndex: string
  label: string
  description: string
  component: ComponentType
  initialize?: () => Promise<void> | void
}

export const testItems: TestItemDef[] = [
  {
    key: '1a-service-endpoints',
    testIndex: '1a',
    label: '1a service endpoints',
    description: 'Database, elasticsearch, and file-access-smb endpoint cards with test and switch.',
    component: TestServiceEndpoints,
  },
  {
    key: '0b-database-schema',
    testIndex: '0b',
    label: '0b database schema',
    description: 'Check database schema integrity and re-initialize tables from init_db.sql + event_push.sql.',
    component: TestDatabaseSchema,
  },
  {
    key: '2a-obsidian-access-points',
    testIndex: '2a',
    label: '2a obsidian access points',
    description: 'List configured Obsidian access points, check root folders, and browse files.',
    component: TestObsidianAccessPoints,
    initialize: () => vaultStore.initializeTestItem('2a'),
  },
  {
    key: '2b-index-update-search',
    testIndex: '2b',
    label: '2b index update and search',
    description: 'Update full or path-only index data, monitor task progress, and search indexed notes.',
    component: TestIndexUpdateSearch,
    initialize: () => vaultStore.initializeTestItem('2b'),
  },
  {
    key: '4-asset',
    testIndex: '4',
    label: '4 asset',
    description: 'Search indexed assets and inspect notes with line references to the selected asset.',
    component: TestAsset,
    initialize: () => vaultStore.initializeTestItem('4'),
  },
  {
    key: '5-reference',
    testIndex: '5',
    label: '5 reference',
    description: 'Inspect forward links and backlinks for one indexed note, then jump across references.',
    component: TestRef,
    initialize: () => vaultStore.initializeTestItem('5'),
  },
]

export const testItemByKey: Record<string, TestItemDef> = Object.fromEntries(
  testItems.map((item) => [item.key, item]),
)

export const testItemKeyDefault = testItems[0]?.key ?? ''
