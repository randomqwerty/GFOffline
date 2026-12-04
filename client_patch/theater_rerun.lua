-- [gf-offline] A theater season run again (the launcher's Events tab: server options theater.event, the stc
-- theater_event id, and theater.start, when it was picked). The client picks the running season from the dates of its
-- own data (Data.GetCurrentTheaterEventInfo over GameData.listTheaterEventInfo), and every season has ended, so the
-- picked one's start, end and close times are moved to begin at theater.start, keeping their lengths.

do
	local ok, err = pcall(function()
		local id = tonumber(GF_OPTIONS["theater.event"])
		local start = tonumber(GF_OPTIONS["theater.start"])
		if id == nil or start == nil or id <= 0 or start <= 0 then
			return
		end
		local util = require 'xlua.util'
		util.hotfix_ex(CS.TheaterEventInfo, 'InitData', function(self)
			self:InitData()
			if self.id ~= id then
				return
			end
			local moved, err2 = pcall(function()
				local s = start
				if self.start_time > 100000000000 then     -- milliseconds
					s = start * 1000
				end
				local d = s - self.start_time
				self.start_time = self.start_time + d
				self.end_time = self.end_time + d
				self.close_time = self.close_time + d
			end)
			if not moved then
				GF_MOD_ERROR("theater rerun", err2)
			end
		end)
	end)
	if not ok then
		GF_MOD_ERROR("theater rerun", err)
	end
end
