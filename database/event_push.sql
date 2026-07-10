begin;

create table if not exists task (
  taskId text primary key,
  vaultId text not null default '',
  taskType text not null default '',
  taskStatus integer not null default 1,
  taskStatusText text not null default 'running',
  taskInfo jsonb not null default '{}'::jsonb,
  createAt timestamptz not null default now(),
  createAtTimezone integer not null default 0,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null default 0,
  startedAt timestamptz,
  startedAtTimezone integer,
  finishedAt timestamptz,
  finishedAtTimezone integer
);

create index if not exists idx_task_vault_update_at
  on task(vaultId, updateAt desc);

create index if not exists idx_task_status_update_at
  on task(taskStatus, updateAt desc);

create or replace function notify_frontend_event()
returns trigger
language plpgsql
as $$
declare
  payload_text text;
  row_vault_id text := '';
  row_obj_id text := '';
  row_task_id text := '';
  row_index_status integer;
  row_message_status integer;
begin
  if TG_TABLE_NAME = 'obj' then
    if TG_OP = 'DELETE' then
      row_vault_id := OLD.vaultId;
      row_obj_id := OLD.objId;
      row_index_status := OLD.indexStatus;
    else
      row_vault_id := NEW.vaultId;
      row_obj_id := NEW.objId;
      row_index_status := NEW.indexStatus;
    end if;
    payload_text := json_build_object(
      'eventName', 'objUpdate',
      'sourceTable', 'obj',
      'operation', TG_OP,
      'vaultId', row_vault_id,
      'objId', row_obj_id,
      'indexStatus', row_index_status
    )::text;

  elsif TG_TABLE_NAME = 'obj_index_message' then
    if TG_OP = 'DELETE' then
      row_vault_id := OLD.vaultId;
      row_obj_id := OLD.objId;
      row_message_status := OLD.messageStatus;
    else
      row_vault_id := NEW.vaultId;
      row_obj_id := NEW.objId;
      row_message_status := NEW.messageStatus;
    end if;
    payload_text := json_build_object(
      'eventName', 'indexMessageUpdate',
      'sourceTable', 'obj_index_message',
      'operation', TG_OP,
      'vaultId', row_vault_id,
      'objId', row_obj_id,
      'messageStatus', row_message_status
    )::text;

  elsif TG_TABLE_NAME = 'task' then
    if TG_OP = 'DELETE' then
      row_task_id := OLD.taskId;
      row_vault_id := OLD.vaultId;
    else
      row_task_id := NEW.taskId;
      row_vault_id := NEW.vaultId;
    end if;
    payload_text := json_build_object(
      'eventName', 'taskUpdate',
      'sourceTable', 'task',
      'operation', TG_OP,
      'vaultId', row_vault_id,
      'taskId', row_task_id,
      'taskStatus', case when TG_OP = 'DELETE' then null else NEW.taskStatus end,
      'taskType', case when TG_OP = 'DELETE' then null else NEW.taskType end
    )::text;

  elsif TG_TABLE_NAME = 'vault' then
    if TG_OP = 'DELETE' then
      row_vault_id := OLD.vaultId;
    else
      row_vault_id := NEW.vaultId;
    end if;
    payload_text := json_build_object(
      'eventName', 'vaultUpdate',
      'sourceTable', 'vault',
      'operation', TG_OP,
      'vaultId', row_vault_id
    )::text;

  else
    return coalesce(NEW, OLD);
  end if;

  perform pg_notify('frontend_event', payload_text);

  if TG_TABLE_NAME = 'obj_index_message' and TG_OP in ('INSERT', 'UPDATE') then
    perform pg_notify('index_worker_wake', row_obj_id);
  end if;

  if TG_OP = 'DELETE' then
    return OLD;
  end if;
  return NEW;
end;
$$;

drop trigger if exists obj_notify_frontend on obj;
create trigger obj_notify_frontend
after insert or update or delete on obj
for each row execute function notify_frontend_event();

drop trigger if exists obj_index_message_notify_frontend on obj_index_message;
create trigger obj_index_message_notify_frontend
after insert or update or delete on obj_index_message
for each row execute function notify_frontend_event();

drop trigger if exists task_notify_frontend on task;
create trigger task_notify_frontend
after insert or update or delete on task
for each row execute function notify_frontend_event();

drop trigger if exists vault_notify_frontend on vault;
create trigger vault_notify_frontend
after insert or update or delete on vault
for each row execute function notify_frontend_event();

commit;
