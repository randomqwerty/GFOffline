-- [gf-offline] The launcher's formation rule same_doll_repeat: any number of copies of one T-Doll in an echelon.
-- The doll list's Confirm (CommonCharacterListController.OnClickConfirm) asks FormationController.CheckGunTeamRepeat for
-- each picked doll: true = may join, false = a copy is already in the echelon (it shows the tip). The list's picking panel
-- (CommonCharacterMemberSelection.CheckCanSelect, on tapping a doll and for greying out) makes the same check, and only
-- that one. With the rule on both answer true. Map deployment and auto-battle formations keep their own checks.

do
	local ok, err = pcall(function()
		if GF_OPTIONS.same_doll_repeat ~= "1" then
			return
		end
		local util = require 'xlua.util'
		util.hotfix_ex(CS.FormationController, 'CheckGunTeamRepeat', function(self, gun, location)
			return true
		end)
		util.hotfix_ex(CS.CommonCharacterMemberSelection, 'CheckCanSelect', function(self, gun, showTip)
			return true
		end)
	end)
	if not ok then
		GF_MOD_ERROR("formation rules", err)
	end
end
