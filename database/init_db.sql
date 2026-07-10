begin;

-- obj.parentObjId + idx_obj_vault_parent support fast fetch of direct children.
-- path is stored in elasticsearch only, not in sql.

create table if not exists vault (
  vaultId text primary key,
  name text not null,
  description text not null default '',
  fileAccessSmbEndpointId text not null default '',
  fileAccessPointId text not null default '',
  fileAccessPointName text not null default '',
  pathRoot text not null default '/',
  metadata jsonb not null default '{}'::jsonb,
  isDeleted boolean not null default false,
  createAt timestamptz not null default now(),
  createAtTimezone integer not null default 0,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null default 0
);

create index if not exists idx_vault_update_at
  on vault(updateAt);

alter table vault
  add column if not exists fileAccessPointId text not null default '';

alter table vault
  add column if not exists fileAccessPointName text not null default '';

create table if not exists obj_tag (
  tagId text primary key,
  name text not null,
  tagKind text not null default '',
  createAt timestamptz not null default now(),
  createAtTimezone integer not null default 0,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null default 0
);

create index if not exists idx_obj_tag_kind_name
  on obj_tag(tagKind, name);

create table if not exists obj (
  objId text primary key,
  vaultId text not null,
  parentObjId text not null default '',
  name text not null,
  isDir boolean not null default false,
  isNote boolean not null default false,
  suffix text not null default '',
  sizeBytes bigint not null default 0,
  modifiedAt timestamptz,
  modifiedAtTimezone integer,
  contentHash text not null default '',
  objVersion bigint not null default 0,
  indexVersion bigint not null default 0,
  indexStatus integer not null default -1,
  indexErrorText text not null default '',
  isDeleted boolean not null default false,
  createAt timestamptz not null default now(),
  createAtTimezone integer not null default 0,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null default 0
);

create index if not exists idx_obj_vault_parent
  on obj(vaultId, parentObjId);

create unique index if not exists idx_obj_vault_parent_name
  on obj(vaultId, parentObjId, name)
  where isDeleted = false;

create index if not exists idx_obj_index_state
  on obj(indexStatus, indexVersion, objVersion, updateAt);

alter table obj drop column if exists path;
alter table obj drop column if exists parentPath;
alter table obj drop constraint if exists obj_vaultid_path_key;

drop index if exists idx_obj_vault_path;

alter table obj
  add column if not exists isNote boolean not null default false;

do $$
begin
  if exists (
    select 1
    from information_schema.columns
    where table_schema = current_schema()
      and table_name = 'obj'
      and column_name = 'isbinary'
  ) then
    update obj
    set isNote = (
      isDir = false
      and lower(coalesce(suffix, '')) in ('.md', '.markdown')
    );

    alter table obj
      drop column isBinary;
  end if;
end $$;

create table if not exists obj_tag_map (
  objId text not null references obj(objId) on delete cascade,
  tagId text not null references obj_tag(tagId) on delete cascade,
  createAt timestamptz not null default now(),
  createAtTimezone integer not null default 0,
  primary key(objId, tagId)
);

create index if not exists idx_obj_tag_map_tag
  on obj_tag_map(tagId);

create table if not exists obj_index_message (
  objId text primary key,
  vaultId text not null,
  messageOperationType text not null,
  messageVersion bigint not null,
  messageStatus integer not null default -1,
  attemptCount integer not null default 0,
  claimVersion bigint not null default 0,
  leaseOwnerId text not null default '',
  leaseExpireAt timestamptz,
  leaseExpireAtTimezone integer,
  errorText text not null default '',
  createAt timestamptz not null default now(),
  createAtTimezone integer not null default 0,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null default 0
);

create index if not exists idx_obj_index_message_claim
  on obj_index_message(messageStatus, leaseExpireAt, updateAt);

create index if not exists idx_obj_index_message_vault
  on obj_index_message(vaultId, messageStatus, updateAt);

commit;
