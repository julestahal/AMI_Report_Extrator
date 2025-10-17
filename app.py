from flask import Flask, request, jsonify, send_file, render_template
from flask_cors import CORS
import pandas as pd
from datetime import datetime
import pytz
import os
import tempfile
import time
from dateutil import parser
from dotenv import load_dotenv
import requests
import re

# Load environment variables
load_dotenv()
api_key = os.getenv("API_KEY")

app = Flask(__name__)
CORS(app)

print("=" * 60)
print("SMC Data Extractor Server Starting...")
print(f"API Key: {'✓ Set' if api_key else '✗ Not set'}")
print("=" * 60)

def format_serial(serial):
    """Format serial number to SMC format (XXXXX-XXXXX)"""
    serial_clean = re.sub(r'\D', '', str(serial))
    serial_padded = serial_clean.zfill(10)
    if len(serial_padded) == 10:
        return f"{serial_padded[:5]}-{serial_padded[5:]}"
    return serial_clean

def get_jwt_token():
    if not api_key:
        raise ValueError("API_KEY is not set in the .env file.")
    
    graphql_url = "https://api.nexus-gy01.smc-energy.com/graphql"
    token_query = {
        "query": f"""
            mutation getToken {{
                getToken(key: "{api_key}") {{
                    jwt
                    result
                }}
            }}
        """
    }

    response = requests.post(graphql_url, json=token_query)
    if response.status_code != 200:
        raise Exception(f"Token request failed: {response.text}")

    return response.json()["data"]["getToken"]["jwt"]

def query_devices_batch(serial_batch, jwt_token, obtained_after, obtained_before):
    serials_string = ",".join(f'"{serial}"' for serial in serial_batch)
    graphql_url = "https://api.nexus-gy01.smc-energy.com/graphql"
    
    device_query = {
        "query": f"""
            query {{
                devices(filter: {{
                    name: [{serials_string}]
                }}) {{
                    id
                    serialNumber
                    online
                    onlineSince
                    lastSeenOnline
                    geolocation {{
                        latitude
                        longitude
                    }}
                    connectionParameters {{
                        smcTelemetry1LoRaWANOTAACallback {{
                            volumeOffsets
                        }}
                    }}
                    servicePoints {{
                        servicePoint {{
                            id
                            servicePointID
                            meterSerialNumber
                            reads(filter: {{obtainedAfter: "{obtained_after}", obtainedBefore: "{obtained_before}"}}, sort: OBTAINED_DESC, limit: 1) {{
                                obtained
                                values {{
                                    magnitude
                                    value {{
                                        n
                                    }}
                                }}
                            }}
                            lastRead {{
                                obtained
                                values {{
                                    magnitude
                                    value {{
                                        n
                                    }}
                                }}
                            }}
                        }}
                    }}
                }}
            }}
        """
    }

    headers = {
        "Authorization": f"Bearer {jwt_token}",
        "Content-Type": "application/json"
    }

    max_retries = 3
    retry_delay = 5

    for attempt in range(max_retries):
        try:
            response = requests.post(graphql_url, headers=headers, json=device_query, timeout=30)
            if response.status_code != 200:
                if attempt == max_retries - 1:
                    raise Exception(f"Device query failed after {max_retries} attempts: {response.text}")
                time.sleep(retry_delay)
                continue
            
            data = response.json()
            if 'data' in data and 'devices' in data['data']:
                return data['data']['devices']
            else:
                raise Exception(f"Unexpected response format: {data}")

        except requests.exceptions.RequestException as e:
            if attempt == max_retries - 1:
                raise Exception(f"Request failed after {max_retries} attempts: {str(e)}")
            time.sleep(retry_delay)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/test', methods=['GET'])
def test_api():
    try:
        jwt_token = get_jwt_token()
        return jsonify({
            'success': True, 
            'message': 'API connection successful',
            'token_obtained': bool(jwt_token)
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/extract', methods=['POST'])
def extract_data():
    try:
        print("Extraction request received")
        
        # Get data from request
        readings_date = request.form.get('readingsDate')
        time_start = request.form.get('timeStart', '00:00')
        time_end = request.form.get('timeEnd', '23:59')
        
        print(f"Date: {readings_date}, Time: {time_start} to {time_end}")
        
        # Get uploaded file
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        print(f"File received: {file.filename}")
        
        # Process the file to get serial numbers
        serials_df = pd.read_csv(file, header=None)
        formatted_serials = serials_df[0].astype(str).apply(format_serial)
        module_serials = formatted_serials.tolist()
        
        print(f"Found {len(module_serials)} serial numbers")
        print(f"First 5: {module_serials[:5]}")
        
        # Time zones setup
        gmt_minus_4 = pytz.timezone("Etc/GMT+4")
        
        # Combine date and time into full datetime objects
        start_time = datetime.strptime(f"{readings_date} {time_start}", "%Y-%m-%d %H:%M")
        end_time = datetime.strptime(f"{readings_date} {time_end}", "%Y-%m-%d %H:%M")
        
        # Localize datetime to GMT-4
        start_local = gmt_minus_4.localize(start_time)
        end_local = gmt_minus_4.localize(end_time)
        
        # Convert to UTC for API query
        obtained_after = start_local.astimezone(pytz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        obtained_before = end_local.astimezone(pytz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        
        print(f"UTC Time Range: {obtained_after} to {obtained_before}")
        
        # Get JWT token
        print("Getting JWT token...")
        jwt_token = get_jwt_token()
        print("JWT token obtained successfully")
        
        # Process in batches (small batch for testing)
        batch_size = 500  # Start with small batches
        serial_batches = [module_serials[i:i + batch_size] for i in range(0, len(module_serials), batch_size)]
        
        print(f"Processing {len(module_serials)} modules in {len(serial_batches)} batches...")
        
        # Process each batch
        rows = []
        total_processed = 0
        
        for i, batch in enumerate(serial_batches, 1):
            print(f"Processing batch {i}/{len(serial_batches)} ({len(batch)} modules)...")
            
            try:
                devices = query_devices_batch(batch, jwt_token, obtained_after, obtained_before)
                
                if not devices:
                    print(f"No devices returned for batch {i}")
                    continue
                
                print(f"Received data for {len(devices)} devices in batch {i}")
                
                for device in devices:
                    serial = device.get('serialNumber', 'Unknown')
                    online = device.get('online', False)
                    online_since = device.get('onlineSince', '')
                    last_seen_online = device.get('lastSeenOnline', '')

                    geolocation = device.get('geolocation') or {}
                    latitude = geolocation.get('latitude', '')
                    longitude = geolocation.get('longitude', '')

                    volumeOffsets = device.get('connectionParameters', {}).get('smcTelemetry1LoRaWANOTAACallback', {}).get('volumeOffsets', [])
                    volumeOffset = volumeOffsets[0] if volumeOffsets else ''

                    # First service point only
                    sp_data = None
                    if device.get('servicePoints'):
                        sp_data = device['servicePoints'][0].get('servicePoint', {})

                    spid = sp_data.get('servicePointID', '') if sp_data else ''
                    meterser = sp_data.get('meterSerialNumber', '') if sp_data else ''

                    # Reads (filtered by date range)
                    read_obtained = ''
                    read_volume = ''
                    read_flow = ''
                    reads = sp_data.get('reads', []) if sp_data else []
                    if reads:
                        read = reads[0]
                        read_obtained = parser.isoparse(read['obtained']).astimezone(gmt_minus_4).strftime("%Y-%m-%d %H:%M:%S")
                        for value in read['values']:
                            mag = value['magnitude'].lower()
                            if mag == 'volume':
                                read_volume = value['value']['n']
                            elif mag == 'flow':
                                read_flow = value['value']['n']

                    # LastRead (latest, not date-filtered)
                    last_read_obtained = ''
                    last_read_volume = ''
                    last_read_flow = ''
                    last_read = sp_data.get('lastRead') if sp_data else None
                    if last_read:
                        last_read_obtained = parser.isoparse(last_read['obtained']).astimezone(gmt_minus_4).strftime("%Y-%m-%d %H:%M:%S")
                        for value in last_read['values']:
                            mag = value['magnitude'].lower()
                            if mag == 'volume':
                                last_read_volume = value['value']['n']
                            elif mag == 'flow':
                                last_read_flow = value['value']['n']

                    rows.append({
                        'Serial Number': serial,
                        'Online': online,
                        'Online Since': online_since,
                        'Last Seen Online': last_seen_online,
                        'Latitude': latitude,
                        'Longitude': longitude,
                        'Service Point ID': spid,
                        'Meter Serial': meterser,
                        'Volume Offset': volumeOffset,
                        'Read Obtained': read_obtained,
                        'Read Volume': read_volume,
                        'Read Flow': read_flow,
                        'LastRead Obtained': last_read_obtained,
                        'LastRead Volume': last_read_volume,
                        'LastRead Flow': last_read_flow
                    })
                
                total_processed += len(devices)
                print(f"Batch {i} completed. Total processed: {total_processed}")
                
            except Exception as batch_error:
                print(f"Error processing batch {i}: {str(batch_error)}")
                # Continue with next batch even if one fails
                continue
            
            # Small delay between batches to avoid rate limiting
            if i < len(serial_batches):
                time.sleep(1)
        
        print(f"Processing completed. Total rows: {len(rows)}")
        
        # Create Excel file with all data
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            df = pd.DataFrame(rows)
            df.to_excel(tmp.name, index=False)
            tmp_filename = tmp.name
        
        # Prepare results for display
        display_results = []
        for row in rows:
            display_results.append({
                'serialNumber': row['Serial Number'],
                'online': 'Yes' if row['Online'] else 'No',
                'onlineSince': row['Online Since'],
                'lastSeenOnline': row['Last Seen Online'],
                'latitude': row['Latitude'],
                'longitude': row['Longitude'],
                'servicePointID': row['Service Point ID'],
                'meterSerial': row['Meter Serial'],
                'volumeOffset': row['Volume Offset'],
                'readObtained': row['Read Obtained'],
                'readVolume': row['Read Volume'],
                'readFlow': row['Read Flow'],
                'lastReadObtained': row['LastRead Obtained'],
                'lastReadVolume': row['LastRead Volume'],
                'lastReadFlow': row['LastRead Flow']
            })
        
        return jsonify({
            'success': True,
            'message': f'Successfully processed {len(rows)} modules',
            'results': display_results,
            'downloadUrl': f'/api/download/{os.path.basename(tmp_filename)}'
        })
    
    except Exception as e:
        print(f"Error in extraction: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return jsonify({'error': str(e)}), 500

@app.route('/api/debug', methods=['GET'])
def debug_info():
    return jsonify({
        'api_key_set': bool(api_key),
        'api_key_length': len(api_key) if api_key else 0,
        'api_key_prefix': api_key[:10] + '...' if api_key else 'None'
    })

@app.route('/api/download/<filename>')
def download_file(filename):
    return send_file(
        os.path.join(tempfile.gettempdir(), filename), 
        as_attachment=True, 
        download_name=f"smc_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    )

if __name__ == '__main__':
    print("Server starting on http://127.0.0.1:5000")
    print("Press CTRL+C to stop the server")
    app.run(debug=True, host='127.0.0.1', port=5000)