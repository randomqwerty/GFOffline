-- [gf-offline] Home screen to-do list: TourGuidInfo.CheckCurGuidTypeCanShow (one row's "show it?" check) throws on
-- data this server doesn't fill, and the throw stops GameTourGuidCtrl.InitDailyData, so the list stays blank.
-- A row whose check throws is hidden instead; its type goes to mod_errors.txt once.
do
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		local logged = {}
		util.hotfix_ex(CS.TourGuidInfo, 'CheckCurGuidTypeCanShow', function(self)
			local good, show = pcall(function() return self:CheckCurGuidTypeCanShow() end)
			if good then
				return show
			end
			local kind = "?"
			pcall(function() kind = tostring(self.Type) .. " (row " .. tostring(self:GetID()) .. ")" end)
			if not logged[kind] then
				logged[kind] = true
				GF_MOD_ERROR("to-do row " .. kind, show)
			end
			return false
		end)
	end)
	if not ok then
		GF_MOD_ERROR("to-do guard", err)
	end
end
