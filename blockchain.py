import hashlib
import json
import os
from time import time
from urllib.parse import urlparse
from uuid import uuid4
import threading
from threading import Event
from flask_cors import CORS
from Crypto.PublicKey import ECC
from Crypto.Signature import DSS
from Crypto.Hash import SHA256
import binascii
import requests
from flask import Flask, jsonify, request

class Wallet:
    """
    Menciptakan, memuat, dan menyimpan kunci privat & publik.
    Mengelola penandatanganan transaksi.
    """
    def __init__(self):
      
        self.private_key = None
        self.public_key = None
        self.load_keys()

    def create_keys(self):
        """Membuat sepasang kunci privat dan publik baru."""
        key = ECC.generate(curve='P-256')
        self.private_key = key
        self.public_key = key.public_key()
        self.save_keys()

    def save_keys(self):
        """Menyimpan kunci ke file."""
        if self.private_key is not None and self.public_key is not None:
            with open('data/wallet.pem', 'wb') as f:
                f.write(self.private_key.export_key(format='PEM').encode('utf-8'))

    def load_keys(self):
        """Memuat kunci dari file wallet.pem, atau membuat yang baru jika tidak ada."""
        try:
            with open('data/wallet.pem', 'rb') as f:
                key_data = f.read()
                key = ECC.import_key(key_data)
                self.private_key = key
                self.public_key = key.public_key()
        except (IOError, ValueError):
            print("Tidak dapat memuat wallet. Membuat wallet baru...")
            self.create_keys()

    @property
    def address(self):
        """Mengembalikan alamat wallet (public key dalam format hex)."""
        return binascii.hexlify(self.public_key.export_key(format='DER')).decode('ascii')

    def sign_transaction(self, sender, recipient, amount):
        """Menandatangani transaksi dengan kunci privat."""
    
        transaction_data = str(sender) + str(recipient) + str(amount)
       
        h = SHA256.new(transaction_data.encode('utf8'))
      
        signer = DSS.new(self.private_key, 'fips-186-3')
       
        signature = signer.sign(h)
        return binascii.hexlify(signature).decode('ascii')

class Blockchain:
    def __init__(self):
        self.storage_file = 'data/blockchain.json'
        self.chain = []
        self.current_transactions = []
        self.nodes = set()
        
        self.load_chain()

        if not self.chain:
            self.new_block(previous_hash='1', proof=100)

    def load_chain(self):
        try:
            if os.path.exists(self.storage_file):
                with open(self.storage_file, 'r') as f:
                    self.chain = json.load(f)
        except (IOError, json.JSONDecodeError) as e:
            self.chain = []

    def save_chain(self):
        try:
            os.makedirs(os.path.dirname(self.storage_file), exist_ok=True)
            with open(self.storage_file, 'w') as f:
                json.dump(self.chain, f, indent=4)
        except IOError as e:
            print(f"Gagal menyimpan rantai: {e}")

    def register_node(self, address):
        parsed_url = urlparse(address)
        self.nodes.add(parsed_url.netloc or parsed_url.path)

    def valid_chain(self, chain):
        last_block = chain[0]
        current_index = 1
        while current_index < len(chain):
            block = chain[current_index]
            if block['previous_hash'] != self.hash(last_block):
                return False
            if not self.valid_proof(last_block['proof'], block['proof'], self.hash(last_block)):
                return False
            last_block = block
            current_index += 1
        return True

    def resolve_conflicts(self):
        neighbours = self.nodes
        new_chain = None
        max_length = len(self.chain)
        for node in neighbours:
            try:
                response = requests.get(f'http://{node}/chain')
                if response.status_code == 200:
                    length = response.json()['length']
                    chain = response.json()['chain']
                    if length > max_length and self.valid_chain(chain):
                        max_length = length
                        new_chain = chain
            except requests.exceptions.ConnectionError:
                pass
        if new_chain:
            self.chain = new_chain
            self.save_chain()
            return True
        return False

    def new_block(self, proof, previous_hash=None):
        """Buat block baru di dalam blockchain dan tambahkan hash-nya."""
        block = {
            'index': len(self.chain) + 1,
            'timestamp': time(),
            'transactions': self.current_transactions,
            'proof': proof,
            'previous_hash': previous_hash or self.hash(self.chain[-1]),
        }
        
        self.current_transactions = []
        
   
        block['hash'] = self.hash(block)
        
        self.chain.append(block)
        self.save_chain()
        return block

  
    def add_transaction(self, sender, recipient, amount, signature):
        """Menambahkan transaksi baru ke daftar transaksi setelah verifikasi."""
        transaction = {
            'sender': sender,
            'recipient': recipient,
            'amount': amount,
            'signature': signature
        }
        if self.verify_transaction(transaction):
            self.current_transactions.append(transaction)
            return True
        return False


    def new_transaction(self, sender, recipient, amount):
        """
        Membuat transaksi baru untuk dimasukkan ke block selanjutnya (tanpa signature).
        Hanya untuk penggunaan internal seperti hadiah mining.
        """
        self.current_transactions.append({
            'sender': sender,
            'recipient': recipient,
            'amount': amount,
        })
        return self.last_block['index'] + 1

    @property
    def last_block(self):
        return self.chain[-1]


    def hash(self,block):
        """
        Membuat hash SHA-256 dari sebuah Block.
        PENTING: Kita membuat salinan blok dan menghapus field 'hash' sebelum hashing
        untuk memastikan konsistensi.
        """
    
        block_for_hashing = block.copy()
        

        block_for_hashing.pop('hash', None)

 
        block_string = json.dumps(block_for_hashing, sort_keys=True).encode()
        return hashlib.sha256(block_string).hexdigest()

    def proof_of_work(self, last_block):
        last_proof = last_block['proof']
        last_hash = self.hash(last_block)
        proof = 0
        while self.valid_proof(last_proof, proof, last_hash) is False:
            proof += 1
        return proof

    @staticmethod
    def valid_proof(last_proof, proof, last_hash):
        guess = f'{last_proof}{proof}{last_hash}'.encode()
        guess_hash = hashlib.sha256(guess).hexdigest()
        return guess_hash[:5] == "00000"
    


    def verify_transaction(self, transaction):
        """Memverifikasi tanda tangan pada sebuah transaksi."""
        try:

            public_key = ECC.import_key(binascii.unhexlify(transaction['sender']))
    
            verifier = DSS.new(public_key, 'fips-186-3')
 
            transaction_data = str(transaction['sender']) + str(transaction['recipient']) + str(transaction['amount'])
            h = SHA256.new(transaction_data.encode('utf8'))

            verifier.verify(h, binascii.unhexlify(transaction['signature']))
            return True
        except (ValueError, TypeError):
            return False

app = Flask(__name__)
CORS(app)


wallet = Wallet()
blockchain = Blockchain()


@app.route('/mine', methods=['POST'])
def mine():

    transactions_to_mine = request.get_json(force=True, silent=True)
    if transactions_to_mine:
        blockchain.current_transactions.extend(transactions_to_mine)

    last_block = blockchain.last_block
    proof = blockchain.proof_of_work(last_block)

    blockchain.new_transaction(sender="0", recipient=wallet.address, amount=1)

    previous_hash = blockchain.hash(last_block)
    block = blockchain.new_block(proof, previous_hash)

    response = {'message': "Blok baru berhasil ditambang!", 'index': block['index'], 'transactions': block['transactions'], 'proof': block['proof'], 'previous_hash': block['previous_hash'], 'hash': block['hash']}
    return jsonify(response), 200


@app.route('/transactions/new', methods=['POST'])
def new_transaction_route():
    values = request.get_json(force=True)
    required = ['recipient', 'amount']
    if not all(k in values for k in required):
        return 'Data tidak lengkap', 400


    signature = wallet.sign_transaction(wallet.address, values['recipient'], values['amount'])

    success = blockchain.add_transaction(wallet.address, values['recipient'], values['amount'], signature)

    if success:
        response = {'message': f'Transaksi akan ditambahkan ke Blok {blockchain.last_block["index"] + 1}'}
        return jsonify(response), 201
    else:
        response = {'message': 'Transaksi tidak valid.'}
        return jsonify(response), 400

@app.route('/chain', methods=['GET'])
def full_chain():
    response = {'chain': blockchain.chain, 'length': len(blockchain.chain)}
    return jsonify(response), 200

@app.route('/nodes/register', methods=['POST'])
def register_nodes():
    values = request.get_json(force=True)
    nodes = values.get('nodes')
    if nodes is None:
        return "Error: Mohon sediakan daftar node yang valid", 400
    for node in nodes:
        blockchain.register_node(node)
    response = {'message': 'Node baru telah ditambahkan', 'total_nodes': list(blockchain.nodes)}
    return jsonify(response), 201

@app.route('/nodes/resolve', methods=['GET'])
def consensus():
    replaced = blockchain.resolve_conflicts()
    if replaced:
        response = {'message': 'Rantai kami telah diganti', 'new_chain': blockchain.chain}
    else:
        response = {'message': 'Rantai kami adalah yang paling otoritatif', 'chain': blockchain.chain}
    return jsonify(response), 200

@app.route('/wallet/address', methods=['GET'])
def get_wallet_address():
    response = {'address': wallet.address}
    return jsonify(response), 200

@app.route('/mine/race', methods=['GET'])
def mine_race():
    miners = {"miner1": "http://miner1:5000/mine", "miner2": "http://miner2:5000/mine"}
    
    pending_transactions = blockchain.current_transactions
    
    race_over = Event()
    winner_info = {}
    start_time = time()

    def start_mining(miner_name, miner_url):
        try:
 
            response = requests.post(miner_url, json=pending_transactions, timeout=300)
            
            if response.status_code == 200 and not race_over.is_set():
                end_time = time()
                computation_time = end_time - start_time
                winner_info.update({
                    'winner_node': miner_name,
                    'computation_time_seconds': computation_time,
                    'block_details': response.json()
                })
                race_over.set()
        except requests.exceptions.RequestException as e:
            print(f"Gagal menghubungi miner {miner_name}: {e}")

    threads = [threading.Thread(target=start_mining, args=(name, url)) for name, url in miners.items()]
    for t in threads: t.start()
    
  
    race_over.wait()


    blockchain.current_transactions = []
    
    all_nodes_to_sync = list(blockchain.nodes)
    all_nodes_to_sync.extend(["node1:5000", "node2:5000", "miner1:5000", "miner2:5000"])
    for node_addr in set(all_nodes_to_sync):
        try:
            requests.get(f"http://{node_addr}/nodes/resolve")
        except requests.exceptions.ConnectionError:
            pass

    return jsonify(winner_info) if winner_info else ("Gagal menambang", 500)


@app.route('/transactions/pending', methods=['GET'])
def get_pending_transactions():
    """Mengembalikan daftar transaksi yang saat ini berada di mempool."""
    return jsonify(blockchain.current_transactions), 200

@app.route('/nodes/get', methods=['GET'])
def get_nodes():
    """Mengembalikan daftar node yang terdaftar."""
    nodes = list(blockchain.nodes)
    response = {'nodes': nodes}
    return jsonify(response), 200

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
