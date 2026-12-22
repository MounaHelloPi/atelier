/* Généré par `python -m tools.site_simulation` : ne pas modifier à la main. */
"use strict";
const DONNEES = {
 "at": "2027-01-15T09:00",
 "ranking": [
  "urgent",
  "due_date"
 ],
 "operations": {
  "ASSEMB": {
   "name": "Assemblage",
   "seconds": 930
  },
  "SURJET": {
   "name": "Surjet",
   "seconds": 540
  },
  "BRODE": {
   "name": "Broderie",
   "seconds": 600
  },
  "FINIT": {
   "name": "Finition",
   "seconds": 510
  }
 },
 "articles": [
  {
   "name": "Hoodie molleton",
   "steps": [
    "ASSEMB",
    "SURJET",
    "FINIT"
   ],
   "skus": [
    "HOOD-MOL-BLEU-48"
   ]
  },
  {
   "name": "Pantalon droit",
   "steps": [
    "ASSEMB",
    "SURJET",
    "FINIT"
   ],
   "skus": [
    "PANT-CRE-NOIR-40"
   ]
  },
  {
   "name": "Veste brodée",
   "steps": [
    "ASSEMB",
    "BRODE",
    "FINIT"
   ],
   "skus": [
    "VEST-MOL-NUIT-50"
   ]
  },
  {
   "name": "Pantalon large",
   "steps": [
    "ASSEMB",
    "SURJET",
    "FINIT"
   ],
   "skus": [
    "PANT-LARGE-BLANC-46",
    "PANT-LARGE-BLANC-48",
    "PANT-LARGE-BLANC-50",
    "PANT-LARGE-BLANC-52",
    "PANT-LARGE-BLANC-54",
    "PANT-LARGE-NOIR-46",
    "PANT-LARGE-NOIR-48",
    "PANT-LARGE-NOIR-50",
    "PANT-LARGE-NOIR-52",
    "PANT-LARGE-NOIR-54",
    "PANT-LARGE-BLEU-46",
    "PANT-LARGE-BLEU-48",
    "PANT-LARGE-BLEU-50",
    "PANT-LARGE-BLEU-52",
    "PANT-LARGE-BLEU-54"
   ]
  }
 ],
 "snapshot": {
  "at": "2027-01-15T08:00:00",
  "workers": [
   {
    "code": "C01",
    "present": true,
    "operations": [
     "ASSEMB",
     "SURJET"
    ],
    "can_cut": true,
    "current_card_id": 77,
    "out": false
   },
   {
    "code": "C02",
    "present": true,
    "operations": [
     "ASSEMB",
     "FINIT"
    ],
    "can_cut": false,
    "current_card_id": null,
    "out": false
   },
   {
    "code": "C03",
    "present": true,
    "operations": [
     "ASSEMB",
     "SURJET"
    ],
    "can_cut": false,
    "current_card_id": 80,
    "out": false
   },
   {
    "code": "C04",
    "present": true,
    "operations": [
     "FINIT",
     "SURJET"
    ],
    "can_cut": true,
    "current_card_id": 54,
    "out": false
   },
   {
    "code": "C05",
    "present": true,
    "operations": [
     "ASSEMB",
     "FINIT"
    ],
    "can_cut": false,
    "current_card_id": null,
    "out": false
   },
   {
    "code": "C06",
    "present": false,
    "operations": [
     "BRODE"
    ],
    "can_cut": false,
    "current_card_id": null,
    "out": false
   }
  ],
  "cards": [
   {
    "id": 54,
    "kind": "cutting",
    "order_id": 5,
    "urgent": false,
    "due_date": "2027-01-28",
    "variant": "PANT-CRE-NOIR-40",
    "operation": null,
    "step": null,
    "batch_number": null,
    "quantity": 60,
    "status": "in_progress",
    "estimated_minutes": null,
    "held_by": null,
    "blocked": null,
    "next": [
     {
      "operation": "ASSEMB",
      "minutes": 930
     },
     {
      "operation": "SURJET",
      "minutes": 540
     },
     {
      "operation": "FINIT",
      "minutes": 510
     }
    ]
   },
   {
    "id": 66,
    "kind": "batch",
    "order_id": 3,
    "urgent": false,
    "due_date": "2027-01-20",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "BRODE",
    "step": 1,
    "batch_number": 4,
    "quantity": 10,
    "status": "paused",
    "estimated_minutes": 100,
    "held_by": "C06",
    "blocked": null,
    "next": []
   },
   {
    "id": 67,
    "kind": "batch",
    "order_id": 3,
    "urgent": false,
    "due_date": "2027-01-20",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "FINIT",
    "step": 2,
    "batch_number": 4,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 85,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 69,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "BRODE",
    "step": 1,
    "batch_number": 1,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 100,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 70,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "FINIT",
    "step": 2,
    "batch_number": 1,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 85,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 72,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "BRODE",
    "step": 1,
    "batch_number": 2,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 100,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 73,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "FINIT",
    "step": 2,
    "batch_number": 2,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 85,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 75,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "BRODE",
    "step": 1,
    "batch_number": 3,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 100,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 76,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "FINIT",
    "step": 2,
    "batch_number": 3,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 85,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 77,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "ASSEMB",
    "step": 0,
    "batch_number": 4,
    "quantity": 10,
    "status": "in_progress",
    "estimated_minutes": 155,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 78,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "BRODE",
    "step": 1,
    "batch_number": 4,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 100,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 79,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "FINIT",
    "step": 2,
    "batch_number": 4,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 85,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 80,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "ASSEMB",
    "step": 0,
    "batch_number": 5,
    "quantity": 10,
    "status": "in_progress",
    "estimated_minutes": 155,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 81,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "BRODE",
    "step": 1,
    "batch_number": 5,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 100,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 82,
    "kind": "batch",
    "order_id": 6,
    "urgent": false,
    "due_date": "2027-01-25",
    "variant": "VEST-MOL-NUIT-50",
    "operation": "FINIT",
    "step": 2,
    "batch_number": 5,
    "quantity": 10,
    "status": "todo",
    "estimated_minutes": 85,
    "held_by": null,
    "blocked": null,
    "next": []
   },
   {
    "id": 83,
    "kind": "cutting",
    "order_id": 7,
    "urgent": false,
    "due_date": "2027-02-01",
    "variant": "HOOD-MOL-BLEU-48",
    "operation": null,
    "step": null,
    "batch_number": null,
    "quantity": 40,
    "status": "todo",
    "estimated_minutes": null,
    "held_by": null,
    "blocked": "material",
    "next": [
     {
      "operation": "ASSEMB",
      "minutes": 620
     },
     {
      "operation": "SURJET",
      "minutes": 360
     },
     {
      "operation": "FINIT",
      "minutes": 340
     }
    ]
   }
  ]
 }
};
