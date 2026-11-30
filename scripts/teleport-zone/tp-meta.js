// ============================================================
//  SCRIPTS / TELEPORT-ZONE / TP-META.JS
//  Names, editor categories, collider modes & draw distance
//  metadata for Teleport Master Zone procedural pieces (tp_*).
// ============================================================
'use strict';

const PIECES_META = {
  tp_plaza: {
    nameRu: 'Круглая площадь телепорта с рельсами',
    nameEn: 'Teleport Turntable Rail Plaza',
    category: 'monuments',
    distClass: 'building',
    multiCollider: true,
    tags: ['площадь', 'брусчатка', 'рельсы', 'turntable', 'rail', 'plaza'],
  },
  tp_spider_walker: {
    nameRu: 'Паровой шагоход-телепорт «Паук»',
    nameEn: 'Steam Spider Walker Transport',
    category: 'transport',
    distClass: 'building',
    multiCollider: true,
    tags: ['паук', 'шагоход', 'паровой', 'транспорт', 'spider', 'walker', 'steampunk'],
  },
  tp_station_house: {
    nameRu: 'Вокзал станции телепорта',
    nameEn: 'Teleport Transit Hall',
    category: 'houses',
    distClass: 'building',
    shape: 'box',
    tags: ['дом', 'вокзал', 'станция', 'фахверк', 'station', 'house', 'hall'],
  },
  tp_dispatcher_booth: {
    nameRu: 'Киоск диспетчера телепорта',
    nameEn: 'Chrono-Dispatch Ticket Booth',
    category: 'shops_stalls',
    distClass: 'building',
    shape: 'box',
    tags: ['киоск', 'будка', 'билеты', 'диспетчер', 'kiosk', 'booth'],
  },
  tp_beacon_pylon: {
    nameRu: 'Эфирный резонансный пилон',
    nameEn: 'Ether Resonance Beacon Pylon',
    category: 'monuments',
    distClass: 'building',
    shape: 'cylinder',
    tags: ['пилон', 'маяк', 'башня', 'эфир', 'pylon', 'beacon'],
  },
  tp_gate_arch: {
    nameRu: 'Арка-портал узла телепортации',
    nameEn: 'Teleport Hub Iron Archway',
    category: 'monuments',
    distClass: 'building',
    multiCollider: true,
    tags: ['арка', 'ворота', 'портал', 'arch', 'gate'],
  },
  tp_bollard_chain: {
    nameRu: 'Ограда тумб с цепью',
    nameEn: 'Chain Bollard Barrier',
    category: 'props',
    distClass: 'prop',
    shape: 'box',
    tags: ['ограда', 'тумба', 'цепь', 'bollard', 'chain'],
  },
  tp_lantern: {
    nameRu: 'Кованый фонарь станции',
    nameEn: 'Forged Iron Station Streetlamp',
    category: 'props',
    distClass: 'prop',
    shape: 'cylinder',
    tags: ['фонарь', 'свет', 'lamp', 'lantern'],
  },
  tp_cargo_crane: {
    nameRu: 'Погрузочный лебёдочный кран',
    nameEn: 'Steampunk Loading Crane',
    category: 'steampunk',
    distClass: 'prop',
    shape: 'box',
    tags: ['кран', 'лебёдка', 'груз', 'crane', 'winch'],
  },
  tp_notice_board: {
    nameRu: 'Стенд расписания телепортов',
    nameEn: 'Teleport Schedule Notice Board',
    category: 'props',
    distClass: 'doodad',
    shape: 'box',
    tags: ['стенд', 'расписание', 'notice', 'schedule', 'board'],
  },
  tp_luggage_cart: {
    nameRu: 'Перронная тележка с сундуками',
    nameEn: 'Expedition Luggage Trolley',
    category: 'transport',
    distClass: 'doodad',
    shape: 'box',
    tags: ['тележка', 'багаж', 'сундуки', 'luggage', 'cart'],
  },
  tp_steam_conduit: {
    nameRu: 'Паровая магистраль на опорах (8 м)',
    nameEn: 'Dual Steam Supply Conduit (8m)',
    category: 'steampunk',
    distClass: 'prop',
    shape: 'box',
    tags: ['труба', 'магистраль', 'пар', 'conduit', 'pipe'],
  },
};

function meta(id) {
  return PIECES_META[id] || {
    nameRu: id,
    nameEn: id,
    category: 'steampunk',
    distClass: 'prop',
    shape: 'box',
    tags: [id],
  };
}

module.exports = { PIECES_META, meta };

