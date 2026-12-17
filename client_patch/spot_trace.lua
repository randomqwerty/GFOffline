-- [gf-offline] Node ownership trace: spot_trace.txt in the game folder, a new file for each map. Off unless spot_trace.on
-- is in the game folder. For every owner change the server sends (change_belong*, night_spots) it writes the node, the
-- owner sent, and the owner in the map data (SpotAction.belong) and on the node's display (DeploymentSpotController.belong)
-- before and after the client applied it; after each turn handler, the state of every node changed so far; and every
-- repaint (UpdateColor) of those nodes that differs from the last one written.

do
	local ok, err = pcall(function()
		local root = CS.UnityEngine.Application.dataPath .. "/../"
		if not CS.System.IO.File.Exists(root .. "spot_trace.on") then
			return
		end
		local util = require 'xlua.util'
		local unpack = table.unpack or unpack
		local function pack(...)
			return {n = select("#", ...), ...}
		end
		local path = root .. "spot_trace.txt"
		local MAX_LINES = 20000
		local count, watched, painted = 0, {}, {}

		local function write(text, mode)
			local f = io and io.open(path, mode or "ab")
			if f then
				f:write(text)
				f:close()
			else
				local w = mode == "wb" and CS.System.IO.File.CreateText(path) or CS.System.IO.File.AppendText(path)
				w:Write(text)
				w:Close()
			end
		end

		local function line(text)
			if count >= MAX_LINES then
				return
			end
			count = count + 1
			pcall(write, os.date("%H:%M:%S ") .. text .. "\n")
		end

		local function node(id)
			local good, s = pcall(function()
				return CS.DeploymentBackgroundController.Instance.listSpot:GetDataById(id)
			end)
			return good and s or nil
		end

		-- "map/shown": SpotAction.belong / DeploymentSpotController.belong
		local function state(id)
			local s = node(id)
			if s == nil then
				return "no node"
			end
			local a = "-"
			pcall(function() a = tostring(s.spotAction.belong:GetHashCode()) end)
			local c = "-"
			pcall(function() c = tostring(s.belong:GetHashCode()) end)
			return a .. "/" .. c
		end

		local function keys(j)
			local out = {}
			pcall(function()
				local e = j.Keys:GetEnumerator()
				while e:MoveNext() do
					out[#out + 1] = e.Current
				end
			end)
			return out
		end

		-- {id, owner} pairs from a change_belong object or a night_spots array
		local function changes(j, key)
			local out = {}
			pcall(function()
				if not (j.IsObject and j:Contains(key)) then
					return
				end
				local v = j:GetValue(key)
				if v.IsArray then
					for i = 0, v.Count - 1 do
						local e = v[i]
						out[#out + 1] = {tonumber(e:GetValue("spot_id"):ToString()), e:GetValue("belong"):ToString()}
					end
				elseif v.IsObject then
					for _, k in ipairs(keys(v)) do
						out[#out + 1] = {tonumber(k), v:GetValue(k):ToString()}
					end
				end
			end)
			return out
		end

		local check_map

		-- runs f, writing each listed node's state before and after
		local function around(label, list, f, ...)
			check_map(false)
			local before = {}
			for i, c in ipairs(list) do
				watched[c[1]] = true
				before[i] = state(c[1])
			end
			local out = pack(pcall(f, ...))
			for i, c in ipairs(list) do
				line(label .. " " .. tostring(c[1]) .. " sent " .. c[2] .. ": " .. before[i] .. " -> " .. state(c[1]))
			end
			if not out[1] then
				line("! " .. label .. ": " .. tostring(out[2]))
				error(out[2], 0)
			end
			return unpack(out, 2, out.n)
		end

		local function hook(class, method, fn)
			local good, e = pcall(util.hotfix_ex, class, method, fn)
			if not good then
				GF_MOD_ERROR("spot trace: " .. method, e)
			end
		end

		local Deploy = CS.DeploymentController
		xlua.private_accessible(Deploy)
		hook(Deploy, "AnalysisDaySpot", function(self, data, belong, surround, ...)
			local list = {}
			for _, k in ipairs(keys(data)) do
				local v = "?"
				pcall(function() v = data:GetValue(k):ToString() end)
				list[#list + 1] = {tonumber(k), v}
			end
			return around("day(" .. tostring(belong) .. (surround and ",surround" or "") .. ")", list,
				function(...) return self:AnalysisDaySpot(data, belong, surround, ...) end, ...)
		end)
		hook(Deploy, "AnalysisNightSpots", function(self, data, play, belong, surround, ...)
			return around("night(" .. tostring(belong) .. ")", changes(data, "night_spots"),
				function(...) return self:AnalysisNightSpots(data, play, belong, surround, ...) end, ...)
		end)
		xlua.private_accessible(CS.MissionAction)
		hook(CS.MissionAction, "AnalysicsSpotChange", function(self, data, ...)
			local list = changes(data, "change_belong")
			for _, c in ipairs(changes(data, "night_spots")) do
				list[#list + 1] = c
			end
			return around("spot change", list, function(...) return self:AnalysicsSpotChange(data, ...) end, ...)
		end)

		-- a new file when the map changes (the RequestStartMissionHandle hook didn't run in game)
		local mission
		check_map = function(first)
			local id
			pcall(function() id = CS.GameData.currentSelectedMissionInfo.id end)
			if first or (id ~= nil and id ~= mission) then
				mission = id
				count, watched, painted = 0, {}, {}
				pcall(write, os.date("%Y-%m-%d %H:%M:%S ") .. "map " .. tostring(id) .. "\n", "wb")
			end
		end

		local function turn(method, first)
			hook(Deploy, method, function(self, ...)
				check_map(first)
				line("> " .. method)
				local out = pack(pcall(function(...) return self[method](self, ...) end, ...))
				local ids = {}
				for id in pairs(watched) do
					ids[#ids + 1] = id
				end
				table.sort(ids)
				local parts = {}
				for _, id in ipairs(ids) do
					parts[#parts + 1] = tostring(id) .. "=" .. state(id)
				end
				line("< " .. method .. (#parts > 0 and (": " .. table.concat(parts, " ")) or ""))
				if not out[1] then
					line("! " .. method .. ": " .. tostring(out[2]))
					error(out[2], 0)
				end
				return unpack(out, 2, out.n)
			end)
		end
		turn("RequestStartMissionHandle", true)
		for _, m in ipairs({"RequestEndAllFriendTurnHandle", "RequestStartEnemyTurnHandle", "RequestEndEnemyTurnHandle",
		                    "RequestStartTurnHandle", "RequestMoveTeamHandle"}) do
			turn(m)
		end

		local Spot = CS.DeploymentSpotController
		xlua.private_accessible(Spot)
		hook(Spot, "UpdateColor", function(self, target, play, ...)
			local id
			pcall(function() id = self.spotInfo.id end)
			if id ~= nil and watched[id] then
				local t = tostring(target)
				pcall(function() t = tostring(target:GetHashCode()) end)
				if painted[id] ~= t then
					painted[id] = t
					line("paint " .. tostring(id) .. " " .. t)
				end
			end
			return self:UpdateColor(target, play, ...)
		end)
	end)
	if not ok then
		GF_MOD_ERROR("spot_trace", err)
	end
end
