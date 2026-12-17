-- [gf-offline] VA-11 HALL-A café talks in the dorm café. Only with the collab_events mod on.
-- The game's own scripts (luapatch collaboration/Va11/DormController, DormCafeCustomerController, VA11Config) are
-- out of PatchList and were written for an older client (PlayGunMemoirAVG then took a story name; it now takes a
-- Package). Rebuilt here: after each VA-11 map 10277-10284 is won, its doll (VA11Config) visits the café with the
-- VA-11 speech bubble (Va11Prefabs/VA11DiscItem); tapping it walks her to the counter and plays AVGTxt/VA11/VA11_<n>
-- (the drink-mixing lines in it run through va11_bartending.lua). The end of each talk tells the server
-- (Index/tips "item_change:<n>", as the game's script did), which gives 100 of item 8002 once per talk.
-- Talks are played in order; the last one played is kept in PlayerPrefs per account (GF_VA11Cafe_<uid>).
-- The café's story list shows the VA-11 bartender (the game's CafeGunMemoirListController script).

if GF_MOD_ON("collab_events") then
	local ok, err = pcall(function()
		local util = require 'xlua.util'
		xlua.private_accessible(CS.DormController)
		xlua.private_accessible(CS.DormCafeController)
		xlua.private_accessible(CS.DormCafeCustomerController)
		xlua.private_accessible(CS.DormUIController)

		local TALKS = {
			{mission = 10277, story = 'VA11_1', gun = 'M870P'}, {mission = 10278, story = 'VA11_2', gun = 'K2'},
			{mission = 10279, story = 'VA11_3', gun = 'OC44'}, {mission = 10280, story = 'VA11_4', gun = 'G36'},
			{mission = 10281, story = 'VA11_5', gun = 'G28'}, {mission = 10282, story = 'VA11_6', gun = 'M16A1'},
			{mission = 10283, story = 'VA11_7', gun = 'M1903'}, {mission = 10284, story = 'VA11_8', gun = 'FN57'},
		}
		local MARK = -11011      -- PlayGunMemoirAVG's id for a VA-11 talk; the game's ids are positive
		local REWARD_ITEM, REWARD = 8002, 100
		local prefs = CS.UnityEngine.PlayerPrefs
		local playing = nil

		local function key()
			return 'GF_VA11Cafe_' .. tostring(CS.GameData.userInfo.userId)
		end

		local function played()
			return tonumber(prefs.GetString(key(), '0')) or 0
		end

		-- the next talk, once its map is won
		local function due()
			local n = played() + 1
			local talk = TALKS[n]
			if talk == nil then
				return nil
			end
			local mission = CS.GameData.listMission:GetDataById(talk.mission)
			if mission ~= nil and mission.winCount > 0 then
				return n, talk
			end
			return nil
		end

		local function counter()
			local dorm = CS.DormController.instance
			return dorm ~= nil and dorm:GetEstablishControllerWithType(CS.EstablishType.CafeCounter_405) or nil
		end

		local function canvas(on)
			CS.DormUIController.Instance.gameObject:GetComponent(typeof(CS.UnityEngine.Canvas)).enabled = on
		end

		-- the café's customer list: the doll whose talk is due comes in
		util.hotfix_ex(CS.DormCafeController, 'GetSkinCodeList', function(groupId)
			local list = CS.DormCafeController.GetSkinCodeList(groupId)
			local good, _, talk = pcall(due)
			if good and talk ~= nil and list ~= nil and not list:Contains(talk.gun) then
				list:Add(talk.gun)
			end
			return list
		end)

		local function talk_to(customer, n)
			pcall(function() CS.UnityEngine.Object.Destroy(customer.discBub.gameObject) end)
			canvas(false)
			local desk = counter()
			if desk ~= nil then
				CS.DormUIController.Instance.interactionController:SetLookAtTarget(desk.transform, CS.UnityEngine.Vector3.up)
			end
			pcall(function()
				customer.aiSelf:SuspendCurrentState()
				customer:PlanInteractWithCounter()
				customer.aiSelf:StartNewState()
			end)
			playing = n
			CS.DormController.instance:PlayGunMemoirAVG(MARK, nil)
		end

		-- her bubble is the VA-11 one; others keep the café's own
		util.hotfix_ex(CS.DormCafeCustomerController, 'ShowReadHint', function(self)
			local good, n, talk = pcall(due)
			if not (good and talk ~= nil and self.codeWithSkinId == talk.gun) then
				return self:ShowReadHint()
			end
			pcall(function() self:CancelTwinkle() end)
			if self.discBub ~= nil then
				pcall(function() CS.UnityEngine.Object.Destroy(self.discBub.gameObject) end)
			end
			local bubble = CS.UnityEngine.Object.Instantiate(CS.ResManager.GetObjectByPath("Va11Prefabs/VA11DiscItem"))
			bubble.transform:SetParent(CS.DormUIController.Instance.ShowLoveParent, false)
			self.discBub = bubble:GetComponent(typeof(CS.DormFloatingController))
			self.discBub.transformTarget = self.transform
			self.discBub:SetOnClick(function()
				local fine, e = pcall(talk_to, self, n)
				if not fine then
					canvas(true)
					GF_MOD_ERROR("va11 cafe talk", e)
				end
			end)
		end)

		-- LoadAI shows the hint only for dolls its memoir data knows
		util.hotfix_ex(CS.DormCafeCustomerController, 'LoadAI', function(self, code, walkIn, isMemoir)
			self:LoadAI(code, walkIn, isMemoir)
			local good, _, talk = pcall(due)
			if good and talk ~= nil and self.codeWithSkinId == talk.gun then
				self:ShowReadHint()
			end
		end)

		-- the talk: the game's memoir steps (counter animation, frozen frame, story), with the VA-11 story
		util.hotfix_ex(CS.DormController, 'PlayGunMemoirAVG', function(self, id, msg)
			if id ~= MARK or playing == nil then
				return self:PlayGunMemoirAVG(id, msg)
			end
			local text = CS.ResManager.GetObjectByPath("AVGTxt/VA11/" .. TALKS[playing].story, ".txt")
			if text == nil then
				GF_MOD_ERROR("va11 cafe", "story missing: " .. TALKS[playing].story)
				playing = nil
				canvas(true)
				return
			end
			self.txtAVG = text
			local desk = counter()
			local ui = CS.DormUIController.Instance
			CS.CommonController.Invoke(function()
				if desk ~= nil then
					pcall(function() desk.arrPieceController[0]:PlayAnim("action") end)
				end
			end, 1, ui)
			CS.CommonController.Invoke(function()
				CS.DormController.instance:StartCoroutine("FreezeFrame", false)
			end, 4.5, self)
			CS.CommonController.Invoke(function()
				CS.DormController.instance:InstantiateAVG()
				canvas(true)
			end, 5, self)
			CS.CommonController.Invoke(function()
				if desk ~= nil then
					pcall(function() desk.arrPieceController[0]:StopAnim() end)
				end
				ui.interactionController:SetLookAtTarget(nil, CS.UnityEngine.Vector3.zero)
			end, 5.5, ui)
		end)

		util.hotfix_ex(CS.DormController, 'OnAVGEnd', function(self)
			self:OnAVGEnd()
			if playing == nil then
				return
			end
			local n = playing
			playing = nil
			prefs.SetString(key(), tostring(n))
			prefs.Save()
			local sb = CS.System.Text.StringBuilder()
			sb:Append('{"tips": "item_change:' .. tostring(n) .. '"}')
			CS.ConnectionController.CreateConnection("Index/tips", "", sb, function()
				pcall(function()
					CS.GameData.AddItem(REWARD_ITEM, REWARD)
					CS.CommonMessageBoxController.Instance:Init(CS.System.String.Format(CS.Data.GetLang(230138), REWARD), nil, nil)
				end)
			end, nil)
			pcall(function() CS.DormUIController.Instance:UpdateRoomSelectDisplay() end)
		end)

		-- the café's story list in VA-11's colours, as during the event (the game's CafeGunMemoirListController
		-- script): its picture swapped for Va11Prefabs/VA11_Bartender
		util.hotfix_ex(CS.CafeGunMemoirListController, 'InitUIElements', function(self)
			self:InitUIElements()
			local good, e = pcall(function()
				local bartender = CS.UnityEngine.Object.Instantiate(CS.ResManager.GetObjectByPath("Va11Prefabs/VA11_Bartender"))
				local picture = self.transform:Find("Image")
				if picture ~= nil then
					picture.gameObject:SetActive(false)
				end
				bartender.transform:SetParent(self.transform, false)
				bartender.transform:SetSiblingIndex(6)
			end)
			if not good then
				GF_MOD_ERROR("va11 cafe bartender", e)
			end
		end)
	end)
	if not ok then
		GF_MOD_ERROR("va11 cafe", err)
	end
end
