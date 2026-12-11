-- Kibo Lite read-only collector, schema 1. No installation/injection code.
-- Field paths and enumeration pattern informed by AzurLua-KIBO contributors (MIT).
-- AzurLua lifecycle/API informed by horizon8964 (MIT). See THIRD_PARTY_LICENSE.txt.
-- Rewritten bounded sampler, session/account isolation, serializer and error handling.

local mod = {}
local MAX_TARGETS, STABLE_SAMPLES, SETTLE_SECONDS = 64, 2, 2
local PUBLISH_SECONDS, POSITION_TOLERANCE_SQ = 1, 1
local clock, sample_acc, publish_acc, sequence = 0, 0, 0, 0
local interval, session_id, world_type, date_type, guid_type = 1, nil, nil, nil, nil
local account_raw, account_token, map_id, player, settle_until = nil, nil, nil, nil, 0
local account_tokens, account_serial, stable = {}, 0, {}
local status, error_code, targets = 'world_unavailable', nil, {}
local observed_count, pending_count, truncated = 0, 0, false
local generated_ms, started = nil, false

local function finite(value)
    return type(value) == 'number' and value == value and value ~= math.huge and value ~= -math.huge
end

local function id_string(value)
    if type(value) == 'number' then
        if not finite(value) or value <= 0 or value ~= math.floor(value) then return nil end
        if math.type and math.type(value) == 'integer' then return tostring(value) end
        if value > 9007199254740991 then return nil end
        return string.format('%.0f', value)
    end
    if type(value) == 'string' and #value <= 128 and value:match('^[1-9][0-9]*$') then return value end
    return nil
end

local function read(g, object, field)
    if object == nil then error('missing_object', 0) end
    return g.get(object, field)
end

local function vector(g, object)
    if object == nil then return nil end
    local x, y, z = read(g, object, 'x'), read(g, object, 'y'), read(g, object, 'z')
    if not finite(x) or not finite(y) or not finite(z) then return nil end
    return {x=x, y=y, z=z}
end

local function wall_time(g)
    local ok, result = pcall(function()
        date_type = date_type or g.find('System', 'DateTime')
        if date_type == nil then return nil end
        local date = g.invoke(date_type, 'get_UtcNow', {})
        local ticks = date and g.invoke(date, 'get_Ticks', {})
        if not finite(ticks) then return nil end
        local milliseconds = math.floor(ticks / 10000 - 62135596800000)
        if milliseconds < 0 then return nil end
        return milliseconds
    end)
    return ok and result or nil
end

local function ensure_session(g)
    if session_id then return true end
    local ok, result = pcall(function()
        guid_type = guid_type or g.find('System', 'Guid')
        if guid_type == nil then return nil end
        local guid = g.invoke(guid_type, 'NewGuid', {})
        local text = guid and g.invoke(guid, 'ToString', {})
        if type(text) ~= 'string' or #text ~= 36 then return nil end
        local a,b,c,d,e = text:match('^(%x+)%-(%x+)%-(%x+)%-(%x+)%-(%x+)$')
        if not a or #a~=8 or #b~=4 or #c~=4 or #d~=4 or #e~=12 then return nil end
        if text == '00000000-0000-0000-0000-000000000000' then return nil end
        return text:lower()
    end)
    if ok then session_id = result end
    return session_id ~= nil
end

local function clear_targets()
    stable, targets = {}, {}
    observed_count, pending_count, truncated = 0, 0, false
end

local function invalidate(next_status, code, clear_context)
    clear_targets()
    status, error_code = next_status, code
    if clear_context then
        account_raw, account_token, map_id, player = nil, nil, nil, nil
    end
end

local function read_context(g)
    world_type = world_type or g.find('Lens.Gameplay.Modules.Azur', 'AzurWorld')
    if world_type == nil then return nil end
    local manager = read(g, world_type, '<playerMgr>k__BackingField')
    local unit = manager and read(g, manager, '<myPlayerUnit>k__BackingField')
    local data = unit and read(g, unit, '<playerData>k__BackingField')
    local account = data and id_string(read(g, data, '<playerId>k__BackingField'))
    local map_data = data and read(g, data, 'mapData')
    local position = map_data and vector(g, read(g, map_data, 'm_PlayerPosition'))
    local area = read(g, world_type, '<areaManager>k__BackingField')
    local state = area and read(g, area, 'curAreaState')
    local map = state and id_string(read(g, state, '_sceneId'))
    if account == nil or map == nil or position == nil then return nil end
    return {account=account, map=map, position=position}
end

local function enumerate(g)
    local manager = g.invoke(world_type, 'get_SpecialMonsterHudManager', {})
    if manager == nil then return nil, 'hud_manager_unavailable' end
    local dictionary = read(g, manager, 'm_MainScreenTipsTargets')
    if dictionary == nil then return nil, 'tips_unavailable' end
    local values = g.invoke(dictionary, 'get_Values', {})
    local iterator = values and g.invoke(values, 'GetEnumerator', {})
    if iterator == nil then return nil, 'enumerator_unavailable' end
    local ok, result = pcall(function()
        local items, ids, count, cut = {}, {}, 0, false
        while count < MAX_TARGETS do
            local moved = g.invoke(iterator, 'MoveNext', {})
            if type(moved) ~= 'boolean' then error('iterator_result_invalid', 0) end
            if not moved then break end
            count = count + 1
            local value = g.invoke(iterator, 'get_Current', {})
            local id = value and id_string(read(g, value, 'WorldMapId'))
            local position = value and vector(g, read(g, value, 'RefreshPosition'))
            -- Zero X/Z is treated as an uninitialized refresh position, never a valid point.
            if id and position and not (position.x == 0 and position.z == 0) then
                if ids[id] then error('duplicate_world_map_id', 0) end
                ids[id] = true
                items[#items+1] = {worldMapId=id, position=position}
            end
        end
        if count == MAX_TARGETS then
            local more = g.invoke(iterator, 'MoveNext', {})
            if type(more) ~= 'boolean' then error('iterator_result_invalid', 0) end
            cut = more
        end
        return {items=items, count=count, cut=cut}
    end)
    -- Dispose changes only this local iterator, never the collection or game parameters.
    pcall(g.invoke, iterator, 'Dispose', {})
    if not ok then return nil, 'enumeration_failed' end
    return result
end

local function filter_stable(items)
    local next_stable, accepted = {}, {}
    for _, item in ipairs(items) do
        local previous = stable[item.worldMapId]
        local count = 1
        if previous then
            local a, b = item.position, previous.position
            local delta = (a.x-b.x)^2 + (a.y-b.y)^2 + (a.z-b.z)^2
            if delta <= POSITION_TOLERANCE_SQ then count = math.min(previous.count + 1, 1000000) end
        end
        next_stable[item.worldMapId] = {position=item.position, count=count}
        if count >= STABLE_SAMPLES then
            accepted[#accepted+1] = {worldMapId=item.worldMapId, position=item.position, consecutiveSamples=count}
        end
    end
    stable = next_stable -- Absence immediately removes a target; no inferred persistent history.
    table.sort(accepted, function(a,b) return a.worldMapId < b.worldMapId end)
    return accepted
end

local function sample(ctx)
    local ready_ok, ready = pcall(ctx.world_ready)
    if not ready_ok or ready ~= true then
        world_type = nil
        invalidate('world_unavailable', nil, true)
        return
    end
    local g = ctx.game
    generated_ms = wall_time(g)
    if not ensure_session(g) then
        invalidate('context_unavailable', 'session_unavailable', true)
        return
    end
    local ok_context, context = pcall(read_context, g)
    if not ok_context or context == nil then
        invalidate('context_unavailable', 'context_read_failed', true)
        return
    end
    if context.account ~= account_raw or context.map ~= map_id then
        clear_targets()
        account_raw, map_id, player = context.account, context.map, context.position
        if not account_tokens[account_raw] then
            account_serial = account_serial + 1
            account_tokens[account_raw] = 'account-' .. tostring(account_serial)
        end
        account_token = account_tokens[account_raw]
        settle_until = clock + SETTLE_SECONDS
    else
        player = context.position
    end
    if clock < settle_until then
        invalidate('map_transition', nil, false)
        return
    end
    local ok_enumeration, result, code = pcall(enumerate, g)
    if not ok_enumeration or result == nil then
        invalidate('error', code or 'enumeration_failed', false)
        return
    end
    -- Re-read context; never label a snapshot with a cached account/map after a failed read.
    local checked_ok, checked = pcall(read_context, g)
    if not checked_ok or checked == nil then
        invalidate('context_unavailable', 'context_recheck_failed', true)
        return
    end
    if checked.account ~= account_raw or checked.map ~= map_id then
        invalidate('map_transition', 'context_changed_during_sample', true)
        return
    end
    player = checked.position
    targets = filter_stable(result.items)
    observed_count, pending_count, truncated = result.count, #result.items - #targets, result.cut
    status, error_code = 'ready', nil
end

local function quote(value)
    if value == nil then return 'null' end
    return '"' .. tostring(value):gsub('[%z\1-\31\\"]', function(c)
        if c == '"' then return '\\"' end
        if c == '\\' then return '\\\\' end
        return string.format('\\u%04x', string.byte(c))
    end) .. '"'
end

local function json_position(value)
    if not value then return 'null' end
    return string.format('{"x":%.3f,"y":%.3f,"z":%.3f}', value.x, value.y, value.z)
end

local function publish(ctx)
    sequence = sequence + 1
    local encoded = {}
    for _, target in ipairs(targets) do
        encoded[#encoded+1] = '{"worldMapId":' .. quote(target.worldMapId) .. ',"position":' ..
            json_position(target.position) .. ',"consecutiveSamples":' .. tostring(target.consecutiveSamples) .. '}'
    end
    local json = table.concat({
        '{"schemaVersion":1,"sequence":', tostring(sequence), ',"sessionId":', quote(session_id),
        ',"generatedAtUnixMs":', generated_ms and string.format('%.0f', generated_ms) or 'null',
        ',"sampleIntervalMs":', tostring(math.floor(interval*1000)), ',"status":', quote(status),
        ',"context":{"accountToken":', quote(account_token), ',"mapId":', quote(map_id), '}',
        ',"player":', json_position(player), ',"targets":[', table.concat(encoded, ','), ']',
        ',"observedCount":', tostring(observed_count), ',"pendingCount":', tostring(pending_count),
        ',"truncated":', truncated and 'true' or 'false', ',"maxTargets":64',
        ',"source":"SpecialMonsterHudManager.m_MainScreenTipsTargets"',
        ',"positionKind":"refresh_position","error":', quote(error_code), '}\n'
    })
    local ok = pcall(ctx.write_state, 'snapshot.json', json)
    if not ok then pcall(ctx.log, 'Kibo Lite: snapshot_write_failed') end
end

function mod.on_start(ctx)
    clock, sample_acc, publish_acc, sequence = 0, 0, 0, 0
    interval, session_id, world_type, date_type, guid_type = 1, nil, nil, nil, nil
    account_tokens, account_serial, settle_until = {}, 0, 0
    generated_ms, started = nil, true
    invalidate('world_unavailable', nil, true)
    -- No game adapter access in on_start, including no lazy manager lookup.
    publish(ctx)
end

function mod.on_tick(ctx, dt)
    if not started or not finite(dt) or dt < 0 then return end
    clock, sample_acc, publish_acc = clock + dt, sample_acc + dt, publish_acc + dt
    local ok_setting, setting = pcall(ctx.setting, 'sample_interval', '1')
    interval = ok_setting and tonumber(setting) == 0.5 and 0.5 or 1
    if dt > 2 then clear_targets() end -- A long callback gap cannot count as consecutive observation.
    local previous_status = status
    if sample_acc >= interval then
        sample_acc = 0 -- Do not run catch-up sampling bursts on the Unity main thread.
        local ok = pcall(sample, ctx)
        if not ok then invalidate('error', 'sample_failed', true) end
    end
    if publish_acc >= PUBLISH_SECONDS or status ~= previous_status then
        publish_acc = 0
        if status == 'world_unavailable' then generated_ms = nil end
        publish(ctx)
    end
end

function mod.on_stop(ctx)
    started, generated_ms = false, nil
    invalidate('stopped', nil, true)
    publish(ctx)
    return true
end

return mod
